"""Shared CLI and MCP tools. Planning and rehearsal never contact Flagsmith."""

import inspect
import re
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Callable, ParamSpec, TypeVar

from ..assign import parse_promo_config
from ..config import CONTROL, VARIANT
from ..rehearsal_config import fields, parse_config, string
from ..rehearse import run_report
from . import ledger
from .admin import Admin, AdminHTTPError, METRIC_AGGREGATIONS, target
from .ledger import Data, Plan
from .llm import BEHAVIOUR_MODEL

P = ParamSpec("P")
T = TypeVar("T")
ROOT = Path(__file__).resolve().parents[2]


class PartialApplyError(ValueError):
    def __init__(self, error: Exception, created_resources: dict[str, int]) -> None:
        self.created_resources = dict(created_resources)
        resources = ", ".join(f"{key}={value}" for key, value in created_resources.items())
        super().__init__(f"{error} Cleanup: review these created Flagsmith resources and remove "
                         f"any orphans ({resources}). See runs/agent/audit.jsonl.")


def audited(function: Callable[P, T]) -> Callable[P, T]:
    signature = inspect.signature(function)

    @wraps(function)
    def call(*args: P.args, **kwargs: P.kwargs) -> T:
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        arguments = dict(bound.arguments)
        actor = arguments.pop("actor", "local")
        for field in ("approval_hash", "approval_prefix"):
            if field in arguments:
                arguments[field] = "[redacted]" if arguments[field] is not None else None
        row = {"ts": ledger.now().isoformat(), "actor": actor, "tool": function.__name__,
               "args": arguments}
        try:
            result = function(*args, **kwargs)
        except Exception as error:
            row["result"] = {"status": "error", "type": type(error).__name__}
            if isinstance(error, PartialApplyError):
                row["result"]["created_resources"] = error.created_resources
            raise
        else:
            summary = {"status": "ok"}
            if isinstance(result, Plan):
                summary["plan_id"] = result.id
            elif isinstance(result, list):
                summary["count"] = len(result)
            elif isinstance(result, dict):
                summary.update({key: result[key] for key in
                                ("id", "experiment_id", "verdict", "dry_run", "refresh_http_status") if key in result})
            row["result"] = summary
            return result
        finally:
            with ledger.journal("audit.jsonl") as stream:
                ledger.append(stream, row)

    return call


@audited
def list_flags(*, actor: str = "local") -> list[Data]:
    admin = Admin(target())
    return list(admin.listing(admin.features))


def positive_id(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("IDs must be positive integers.")


@audited
def get_experiment(id: int, *, actor: str = "local") -> Data:
    positive_id(id)
    admin = Admin(target())
    return admin.call("GET", f"{admin.experiments}{id}/")


@audited
def experiment_results(id: int, *, refresh: bool = False, actor: str = "local") -> Data:
    positive_id(id)
    admin = Admin(target())
    path = f"{admin.experiments}{id}/results/"
    if not refresh:
        return admin.call("GET", path)
    try:
        admin.call("POST", path + "refresh/")
    except AdminHTTPError as error:
        # An experiment can be unstarted, final, or inside the refresh cooldown.
        if error.status not in (400, 429):
            raise
        return {**admin.call("GET", path), "refresh_http_status": error.status}
    return admin.call("GET", path)


@audited
def rehearse(config_dict: Data, *, actor: str = "local") -> Data:
    if config_dict.get("behaviour_model") != BEHAVIOUR_MODEL:
        raise ValueError("Use the bundled behaviour_model path.")
    config = parse_config(config_dict, ROOT)
    return run_report(config, "offline", 15_000, 14, 7)


def validate_action(action: str, params: Data) -> Data:
    if action == "create_experiment":
        fields(params, action, ("config", "goal"), ("start", "power_plan", "traffic_budget"))
        config = fields(params["config"], "config", ("flag_key", "control_key", "variant_key",
                        "offers", "primary", "guardrails", "mde", "alpha", "power",
                        "behaviour_model"), ("secondary",))
        if config["behaviour_model"] != BEHAVIOUR_MODEL:
            raise ValueError("Use the bundled behaviour_model path.")
        parsed = parse_config(config, ROOT)
        if (parsed.control_key != "control" or
                any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", key)
                    for key in (parsed.flag_key, parsed.variant_key))):
            raise ValueError("Use control as the baseline and simple Flagsmith keys.")
        for metric in (parsed.primary, *parsed.guardrails, *parsed.secondary):
            if METRIC_AGGREGATIONS.get(metric.event) != metric.aggregation:
                raise ValueError("Experiment metrics must match the configured Flagsmith metrics.")
        start = params.get("start", False)
        if type(start) is not bool:
            raise ValueError("start must be a boolean.")
        string(params["goal"], "goal")
        if "power_plan" in params:
            sizing = fields(params["power_plan"], "power_plan", ("required_shoppers", "required_days"))
            for value in sizing.values():
                positive_id(value)
        if "traffic_budget" in params:
            budget = fields(params["traffic_budget"], "traffic_budget", ("shoppers", "days"))
            for value in budget.values():
                positive_id(value)
        return {**params, "start": start}
    if action == "set_promo_config":
        fields(params, action, ("config",))
        fields(params["config"], "config", (CONTROL, VARIANT))
        parse_promo_config(ledger.canonical(params["config"]))
    elif action in ("kill_switch_on", "kill_switch_off"):
        fields(params, action, (), ("experiment_id", "flag", "complete_with_control"))
        if "flag" in params:
            if (action != "kill_switch_on" or "experiment_id" not in params
                    or not re.fullmatch(r"[a-zA-Z0-9_-]+", string(params["flag"], "flag"))):
                raise ValueError("Scoped kill requires an experiment ID and flag name.")
        if "complete_with_control" in params:
            if "flag" not in params or params["complete_with_control"] is not True:
                raise ValueError("Control completion requires a scoped kill switch.")
        if "experiment_id" in params:
            positive_id(params["experiment_id"])
    elif action == "ship_winner":
        fields(params, action, ("experiment_id", "winner"), ("variant_id",))
        positive_id(params["experiment_id"])
        if params["winner"] == "variant":
            positive_id(params.get("variant_id"))
        elif params["winner"] != "control" or "variant_id" in params:
            raise ValueError("Select control or supply the winning variant option ID.")
    elif action == "archive_variant":
        fields(params, action, ("experiment_id", "loser"))
        positive_id(params["experiment_id"])
        if params["loser"] not in ("control", "variant"):
            raise ValueError("loser must be control or variant.")
    else:
        raise ValueError(f"Unsupported action {action!r}.")
    return params


@audited
def propose_plan(action: str, params: Data, *, actor: str = "local") -> Plan:
    ttl = ledger.T2_TTL_SECONDS if actor == ledger.T2_ACTOR else None
    return ledger.create(action, {**validate_action(action, params), "target": target()},
                         ttl_seconds=ttl)


@audited
def apply(plan_id: str, approval_hash: str, *, confirm: bool = False, start: bool = False,
          actor: str = "local", approval_prefix: str | None = None) -> Data:
    destination = target()
    plan = ledger.authorize(plan_id, approval_hash, consume=False, actor=actor, target=destination,
                            approval_prefix=approval_prefix)
    if start and plan.action != "create_experiment":
        raise ValueError("--start requires a create_experiment plan.")
    if start and not plan.params["start"]:
        replacement = propose_plan(plan.action, {
            **{key: value for key, value in plan.params.items() if key != "target"}, "start": True,
        }, actor=actor)
        return {"dry_run": True, "replacement_plan": asdict(replacement)}
    if not confirm:
        return {"dry_run": True, "plan": asdict(plan)}
    if not destination["environment"]:
        raise ValueError("Set FLAGSMITH_ENVIRONMENT_ID before approving a plan.")
    if destination["project"] is None:
        raise ValueError("Set FLAGSMITH_PROJECT_ID before approving a plan.")
    plan = ledger.authorize(plan_id, approval_hash, consume=True, actor=actor, target=destination,
                            approval_prefix=approval_prefix)
    admin = Admin(destination)
    try:
        result = admin.execute(plan)
    except Exception as error:
        if admin.created_resources:
            raise PartialApplyError(error, admin.created_resources) from error
        raise
    if plan.action == "ship_winner":
        result["archive_plan"] = asdict(propose_plan("archive_variant", {
            "experiment_id": plan.params["experiment_id"],
            "loser": "control" if plan.params["winner"] == "variant" else "variant",
        }, actor=actor))
    return {"dry_run": False, **result}
