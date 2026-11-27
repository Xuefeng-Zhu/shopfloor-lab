"""Local, append-only plan and approval journal."""

import fcntl
import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
from pathlib import Path
from typing import Any, TextIO
from uuid import uuid4

Data = dict[str, Any]
RUN_DIR = Path("runs/agent")
TTL = timedelta(minutes=30)
T2_TTL_SECONDS = 6 * 60 * 60
T2_ACTOR = "t2_live_run"


def now() -> datetime:
    return datetime.now(timezone.utc)


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@dataclass(frozen=True)
class Plan:
    id: str
    action: str
    params: Data
    created_at: str
    sha256: str


@dataclass(frozen=True)
class TimedPlan(Plan):
    ttl_seconds: int


def _plan(content: Data) -> Plan:
    return (TimedPlan if "ttl_seconds" in content else Plan)(**content)


@contextmanager
def journal(name: str) -> Iterator[TextIO]:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    with (RUN_DIR / name).open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        yield stream


def append(stream: TextIO, row: Data) -> None:
    stream.write(canonical(row) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


def create(action: str, params: Data, *, ttl_seconds: int | None = None) -> Plan:
    content = {"id": uuid4().hex, "action": action, "params": params, "created_at": now().isoformat()}
    if ttl_seconds is not None:
        content["ttl_seconds"] = ttl_seconds
    plan = _plan({**content, "sha256": digest(content)})
    with journal("plans.jsonl") as stream:
        append(stream, {"event": "plan", **content, "sha256": plan.sha256})
    return plan


def load_plan(reference: str) -> Plan:
    """Resolve a plan UUID or an unambiguous UUID or SHA-256 prefix."""
    with journal("plans.jsonl") as stream:
        rows = [json.loads(line) for line in stream]
    plans = [row for row in rows if row["event"] == "plan"]
    matches = [row for row in plans if row["id"] == reference]
    if not matches and len(reference) >= 8:
        matches = [row for row in plans if row["id"].startswith(reference)
                   or row["sha256"].startswith(reference)]
    if len(matches) != 1:
        raise ValueError("Unknown or ambiguous plan reference.")
    row = matches[0]
    return _plan({key: value for key, value in row.items() if key != "event"})


def _legacy_t2_plan(plan_id: str) -> bool:
    # Plans written before staged execution have no hashed lifetime. Use the
    # proposal audit receipt to distinguish old T2 plans from ordinary plans.
    path = RUN_DIR / "audit.jsonl"
    if not path.exists():
        return False
    with journal("audit.jsonl") as stream:
        for line in stream:
            row = json.loads(line)
            if (row.get("actor") == T2_ACTOR and row.get("tool") == "propose_plan"
                    and row.get("result", {}).get("plan_id") == plan_id):
                return True
    return False


def authorize(plan_id: str, approval_hash: str, *, consume: bool, actor: str,
              target: Data, approval_prefix: str | None = None) -> Plan:
    with journal("plans.jsonl") as stream:
        rows = [json.loads(line) for line in stream]
        row = next((r for r in rows if r["event"] == "plan" and r["id"] == plan_id), None)
        if row is None:
            raise ValueError("Unknown plan.")
        content = {key: value for key, value in row.items() if key not in ("event", "sha256")}
        if (not approval_hash.isascii() or not compare_digest(row["sha256"], approval_hash)
                or digest(content) != row["sha256"]):
            raise ValueError("Approval hash does not match the plan.")
        if approval_prefix is not None and not _unique_prefix(
            rows, plan_id, row["sha256"], approval_prefix
        ):
            raise ValueError("Approval prefix is invalid or ambiguous.")
        age = now() - datetime.fromisoformat(row["created_at"])
        lifetime = TTL
        if "ttl_seconds" in row:
            lifetime = timedelta(seconds=row["ttl_seconds"])
        elif actor == T2_ACTOR and age >= TTL and _legacy_t2_plan(plan_id):
            lifetime = timedelta(seconds=T2_TTL_SECONDS)
        if not timedelta(0) <= age < lifetime:
            raise ValueError("Plan expired or dated in the future.")
        if any(r["event"] == "approval" and r["id"] == plan_id for r in rows):
            raise ValueError("Plan already used.")
        if row["params"]["target"] != target:
            raise ValueError("Flagsmith target changed since proposal.")
        if consume:
            append(stream, {"event": "approval", "id": plan_id, "sha256": approval_hash,
                            "ts": now().isoformat(), "actor": actor})
        return _plan({**content, "sha256": row["sha256"]})


def _unique_prefix(rows: Iterator[Data] | list[Data], plan_id: str, sha256: str,
                   prefix: str) -> bool:
    return 8 <= len(prefix) <= 64 and sha256.startswith(prefix) and not any(
        row["event"] == "plan" and row["id"] != plan_id and row["sha256"].startswith(prefix)
        for row in rows
    )


def unique_prefix(plan: Plan, prefix: str) -> bool:
    """Check for collisions with every other journaled plan, including used plans."""
    with journal("plans.jsonl") as stream:
        return _unique_prefix(map(json.loads, stream), plan.id, plan.sha256, prefix)
