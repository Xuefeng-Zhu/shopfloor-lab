"""Shopfloor Agent MCP server over stdio."""

from dataclasses import asdict

from pydantic import BaseModel
from mcp.types import ToolAnnotations

try:
    from mcp.server.mcpserver import Context, MCPServer
except ImportError:
    from mcp.server.fastmcp import Context, FastMCP as MCPServer

from . import tools
from .ledger import Data

server = MCPServer("Shopfloor Agent")
READ_ONLY = ToolAnnotations(readOnlyHint=True)


@server.tool(annotations=READ_ONLY)
def list_flags() -> list[Data]:
    """List Flagsmith project flags."""
    return tools.list_flags(actor="mcp")


@server.tool(annotations=READ_ONLY)
def get_experiment(id: int) -> Data:
    """Read a Flagsmith experiment."""
    return tools.get_experiment(id, actor="mcp")


@server.tool(annotations=ToolAnnotations(destructiveHint=False, idempotentHint=True))
def experiment_results(id: int) -> Data:
    """Request a warehouse results refresh and read the latest available snapshot."""
    return tools.experiment_results(id, actor="mcp")


@server.tool(annotations=READ_ONLY)
def rehearse(config_dict: Data) -> Data:
    """Evaluate a two-arm promo offline with the bundled behaviour model."""
    return tools.rehearse(config_dict, actor="mcp")


@server.tool(annotations=ToolAnnotations(destructiveHint=False))
def propose_plan(action: str, params: Data) -> Data:
    """Save a local plan for review. Use start=true in a create_experiment plan to include startup."""
    return asdict(tools.propose_plan(action, params, actor="mcp"))


class HumanApproval(BaseModel):
    approval_hash: str


@server.tool(annotations=ToolAnnotations(destructiveHint=True))
async def approve_and_apply(plan_id: str, approval_hash: str, ctx: Context) -> Data:
    """Preview the plan and apply only after a human confirms its hash in the client."""
    preview = tools.apply(plan_id, approval_hash, actor="mcp")
    try:
        reply = await ctx.elicit(
            f"Approve this Flagsmith plan by pasting its SHA-256 from the plan output. "
            f"Review the plan first. {preview['plan']}",
            schema=HumanApproval,
        )
    except Exception:
        raise ValueError("Human confirmation is unavailable in this client. Use the CLI approval command.") from None
    if reply.action != "accept" or reply.data is None:
        return {"dry_run": True, "status": "approval declined"}
    if reply.data.approval_hash != approval_hash:
        raise ValueError("The human-entered hash must match the requested approval hash.")
    return tools.apply(plan_id, reply.data.approval_hash, confirm=True, actor="mcp")


if __name__ == "__main__":
    server.run()
