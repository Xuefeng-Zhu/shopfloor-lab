"""Generate, rehearse, and present experiments for human approval."""

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import typer
from click import ClickException
from rich.console import Console
from rich.table import Table

from ..config import MARGIN_TOLERANCE, VARIANT
from ..rehearsal_config import parse_config
from ..rehearse import directional_bounds
from . import tools
from .admin import Admin, target
from .approvers import FileApprover, StdinApprover
from .ledger import Data, Plan, canonical
from .llm import TEMPLATE, provider

app = typer.Typer(invoke_without_command=True, no_args_is_help=True)
LIVE_VERDICTS = ("Run it live", "Run it live (sized)")
VERDICTS = {**dict.fromkeys(LIVE_VERDICTS, 2), "Redesign": 1, "Don't bother": 0}


@dataclass(frozen=True)
class Candidate:
    index: int
    config: Data
    report: Data

    @property
    def primary_lift(self) -> float:
        metric = self.report["primary"]
        lift = (metric["estimate"] or {}).get("lift")
        return -math.inf if lift is None else lift * (1 if metric["direction"] == "increase" else -1)

    @property
    def guardrail_headroom(self) -> float:
        return min(
            directional_bounds(metric)[0] + metric["tolerance"]
            if (metric["estimate"] or {}).get("ci") else -math.inf
            for metric in self.report["guardrails"]
        )


def validate_candidate(config: Data, mde: float = 0.03) -> None:
    if not isinstance(config, dict):
        raise ValueError("Expected a config object.")
    if config.get("behaviour_model") != TEMPLATE["behaviour_model"]:
        raise ValueError("Expected the bundled behaviour model.")
    parse_config(config, tools.ROOT)
    locked_fields = {key: value for key, value in TEMPLATE.items() if key != "offers"}
    locked_fields["mde"] = mde
    if ({key: value for key, value in config.items() if key != "offers"} != locked_fields
            or config["offers"]["control"] != TEMPLATE["offers"]["control"]):
        raise ValueError("Candidate changed the common control or preregistration.")


def rank(candidates: list[Candidate]) -> list[Candidate]:
    return sorted(candidates, key=lambda candidate: (
        VERDICTS[candidate.report["verdict"]], candidate.guardrail_headroom >= 0,
        candidate.primary_lift, candidate.guardrail_headroom,
    ), reverse=True)


def print_plan(plan: Plan) -> None:
    typer.echo(json.dumps(asdict(plan), indent=2, ensure_ascii=False))
    typer.echo(f"Approval command: python -m shopfloor agent approve {plan.id} --apply")


@app.callback()
def generate(
    ctx: typer.Context,
    goal: str = typer.Option("", help="Goal for the proposed promotions."),
    model: str | None = typer.Option(None, help="Provider or provider:model."),
    candidates: int = typer.Option(4, min=1, max=20),
    mde: float = typer.Option(0.03, min=0, max=1,
                              help="Preregistered relative revenue lift, e.g. 0.05 for 5%."),
) -> None:
    """Rehearse promotion candidates or review and approve saved plans."""
    if ctx.invoked_subcommand:
        return
    if not goal.strip():
        raise typer.BadParameter("Provide an experiment goal.", param_hint="--goal")
    if not math.isfinite(mde) or mde <= 0:
        raise typer.BadParameter("Use a positive relative effect.", param_hint="--mde")
    typer.echo(f"Generating {candidates} candidates. Rehearsal uses 15,000 shoppers for 14 days.")
    try:
        configs = json.loads(provider(model).generate(goal, candidates, mde))
        if not isinstance(configs, list) or len(configs) != candidates:
            raise ValueError(f"Expected a JSON array of exactly {candidates} rehearsal configs.")
    except Exception as error:
        raise ClickException(f"Candidate generation failed ({type(error).__name__}): {error}") from None
    rehearsed = []
    rejected = []
    seen = set()
    for index, config in enumerate(configs, 1):
        try:
            validate_candidate(config, mde)
            offer = {key: value for key, value in config["offers"]["treatment"].items() if key != "label"}
            fingerprint = canonical(offer)
            if fingerprint in seen:
                raise ValueError("Duplicate treatment terms.")
            seen.add(fingerprint)
            typer.echo(f"Rehearsing candidate {index}/{candidates}.")
            rehearsed.append(Candidate(index, config, tools.rehearse(config, actor="cli")))
        except ValueError as error:
            rejected.append((str(index), "—", "Rejected", "—", "—", str(error)))
    ranked = rank(rehearsed)
    table = Table("Candidate", "Treatment", "Verdict", "Primary lift", "Margin CI low", "Reason")
    for item in ranked:
        margin = item.guardrail_headroom - MARGIN_TOLERANCE
        table.add_row(str(item.index), item.config["offers"]["treatment"]["label"],
                      item.report["verdict"], percentage(item.primary_lift), percentage(margin),
                      item.report["reason"])
    for row in rejected:
        table.add_row(*row)
    Console(highlight=False, markup=False).print(table)
    if ranked and ranked[0].report["verdict"] in LIVE_VERDICTS and ranked[0].guardrail_headroom >= 0:
        try:
            choice = ranked[0]
            params = {"goal": goal, "config": choice.config}
            if choice.report["verdict"] == "Run it live (sized)":
                params["power_plan"] = {key: choice.report["power_plan"][key]
                                        for key in ("required_shoppers", "required_days")}
            plan = tools.propose_plan("create_experiment", params, actor="cli")
        except ValueError as error:
            raise typer.BadParameter(str(error)) from None
        print_plan(plan)
    else:
        typer.echo("No candidate qualified for live testing. No approval plan was created.")


def percentage(value: float) -> str:
    return f"{value:+.2%}" if math.isfinite(value) else "—"


@app.command()
def approve(
    plan_id: str,
    apply: bool = typer.Option(False, "--apply"),
    start: bool = typer.Option(False, "--start"),
    demo_approver: Path | None = typer.Option(
        None, "--demo-approver", help="Read the approval hash from a separate operator file."),
) -> None:
    """Read an operator's approval, then preview or apply the plan."""
    try:
        approver = FileApprover(demo_approver) if demo_approver is not None else StdinApprover()
        approval_hash = approver.wait().sha256
        result = tools.apply(plan_id, approval_hash, confirm=apply, start=start, actor="cli")
    except (ValueError, OSError) as error:
        raise typer.BadParameter(str(error)) from None
    if replacement := result.get("replacement_plan"):
        typer.echo("Starting changes the approved scope. Review the replacement plan.")
        print_plan(Plan(**replacement))
    elif plan := result.get("archive_plan"):
        typer.echo(json.dumps({key: value for key, value in result.items() if key != "archive_plan"}))
        typer.echo("Proposed follow-up to retire the losing arm.")
        print_plan(Plan(**plan))
    else:
        typer.echo(json.dumps(result, indent=2))


def margin_status(snapshot: Data, metric_id: int) -> tuple[float, float] | None:
    hypothesis = snapshot.get("hypothesis", "")
    try:
        config = json.loads(hypothesis).get("rehearsal", {})
    except (ValueError, AttributeError, TypeError):
        config = {}
    if not isinstance(config, dict):
        config = {}
    variant = config.get("variant_key", VARIANT)
    guardrail = next((row for row in config.get("guardrails", []) if row["event"] == "gross_margin"),
                     {"direction": "increase", "tolerance": MARGIN_TOLERANCE})
    payload = (snapshot.get("results") or {}).get("payload") or {}
    metric = next((row for row in payload.get("metrics", [])
                   if row["metric_id"] == metric_id), {})
    inference = (metric.get("inference") or {}).get(variant) or {}
    bound = (inference.get("ci_low") if guardrail["direction"] == "increase" else
             -inference["ci_high"] if inference.get("ci_high") is not None else None)
    if type(bound) not in (float, int) or not math.isfinite(bound):
        return None
    return bound, guardrail["tolerance"]


@app.command()
def watch(experiment: int = typer.Option(..., min=1), refresh: bool = False) -> None:
    """Read an experiment and propose a kill switch when margin is at risk."""
    try:
        snapshot = tools.experiment_results(experiment, refresh=refresh, actor="cli")
        if snapshot.get("results") and "hypothesis" not in snapshot:
            experiment_data = tools.get_experiment(experiment, actor="cli")
            snapshot = {**snapshot, "hypothesis": experiment_data.get("hypothesis", "")}
        status = (margin_status(snapshot, Admin(target()).metric_id("gross_margin", "sum"))
                  if snapshot.get("results") else None)
        if status is None:
            typer.echo("Margin results are unavailable. Use --refresh to request asynchronous processing.")
            return
        bound, tolerance = status
        typer.echo(f"Experiment {experiment}: directional margin CI bound {bound:+.2%} "
                   f"(limit {-tolerance:+.2%}).")
        if bound < -tolerance:
            print_plan(tools.propose_plan("kill_switch_on", {"experiment_id": experiment}, actor="cli"))
        else:
            typer.echo("Margin guardrail clears.")
    except (ValueError, OSError) as error:
        raise typer.BadParameter(str(error)) from None
