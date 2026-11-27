import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from scripts import t2_live_run
from shopfloor.agent import ledger
from shopfloor.agent.approvers import FileApprover, GitHubIssueApprover, StdinApprover


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(ledger, "RUN_DIR", tmp_path)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)


def comment(plan, **overrides):
    timestamp = (ledger.now() + timedelta(seconds=1)).isoformat()
    return {"id": 1, "html_url": "https://github.com/demo/repo/issues/7#issuecomment-1",
            "user": {"login": "Xuefeng-Zhu"}, "created_at": timestamp, "updated_at": timestamp,
            "body": f"approve {plan.sha256[:8]}", **overrides}


def reply(rows, next_url=None):
    return SimpleNamespace(status_code=200, json=lambda: rows,
                           links={"next": {"url": next_url}} if next_url else {})


def journal(name):
    return [json.loads(line) for line in (ledger.RUN_DIR / name).read_text().splitlines()]


@pytest.mark.parametrize("token", [None, "fake-token"])
def test_github_accepts_first_eligible_comment_across_pages(monkeypatch, token):
    plan = ledger.create("example", {})
    approver = GitHubIssueApprover("demo/repo", 7)
    if token:
        monkeypatch.setenv("GITHUB_TOKEN", token)
    early = comment(plan, body=f"approve {plan.sha256[:12]}\nReviewed")
    late_time = (ledger.now() + timedelta(minutes=1)).isoformat()
    late = comment(plan, id=2, created_at=late_time, updated_at=late_time)
    urls = []

    def get(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        assert kwargs["headers"].get("Authorization") == (f"Bearer {token}" if token else None)
        urls.append(url)
        if len(urls) == 1:
            return reply([late], approver.api_url + "?page=2")
        return reply([early])

    monkeypatch.setattr("requests.get", get)
    approval = approver.wait(plan)
    assert urls == [approver.api_url, approver.api_url + "?page=2"]
    assert approval.sha256 == plan.sha256
    assert approval.comment == journal("audit.jsonl")[0]["comment"] == {
        "id": 1, "html_url": early["html_url"], "author": "Xuefeng-Zhu",
        "created_at": early["created_at"],
    }


@pytest.mark.parametrize("reason", [
    "wrong_author", "old_hash", "old_comment", "same_time", "edited", "short", "bad_boundary",
    "uppercase", "quoted", "ambiguous",
])
def test_github_rejects_invalid_comment(monkeypatch, reason):
    old = ledger.create("old", {})
    plan = ledger.create("example", {})
    row = comment(plan)
    if reason == "ambiguous":
        with ledger.journal("plans.jsonl") as stream:
            ledger.append(stream, {"event": "plan", "id": "other",
                                   "sha256": plan.sha256[:8] + "0" * 56})
    elif reason == "wrong_author":
        row["user"]["login"] = "other"
    elif reason in ("old_comment", "same_time"):
        row["created_at"] = row["updated_at"] = (
            old.created_at if reason == "old_comment" else plan.created_at
        )
    elif reason == "edited":
        row["updated_at"] = (ledger.now() + timedelta(minutes=1)).isoformat()
    else:
        row["body"] = {
            "old_hash": f"approve {old.sha256}", "short": f"approve {plan.sha256[:7]}",
            "bad_boundary": f"approve {plan.sha256[:8]}extra",
            "uppercase": f"Approve {plan.sha256}", "quoted": f"> approve {plan.sha256}",
        }[reason]
    monkeypatch.setattr("requests.get", lambda *args, **kwargs: reply([row]))
    with pytest.raises(TimeoutError, match="Timed out waiting"):
        GitHubIssueApprover("demo/repo", 7, timeout_seconds=0).wait(plan)
    assert not (ledger.RUN_DIR / "audit.jsonl").exists()


def test_local_approvers(monkeypatch, tmp_path):
    plan = ledger.create("example", {})
    path = tmp_path / "approval"
    path.write_text(plan.sha256 + "\n")
    monkeypatch.setattr("typer.prompt", lambda _: plan.sha256)
    assert StdinApprover().wait(plan).sha256 == FileApprover(path).wait(plan).sha256 == plan.sha256


@pytest.mark.parametrize("name", ["Development", "Production"])
def test_only_smoke_is_allowed(name):
    calls = []

    def call(method, path):
        calls.append((method, path))
        return {"name": name, "api_key": "other", "project": 1}

    admin = SimpleNamespace(call=call, base="environments/other", project=1, environment="other")
    with pytest.raises(ValueError, match="Smoke"):
        t2_live_run.verify_smoke(admin, "other")
    assert calls == [("GET", "environments/other/")]


def test_dry_run_refuses_a_mismatched_sdk_key():
    with pytest.raises(SystemExit) as error:
        t2_live_run.main(["--repo", "demo/repo", "--issue", "7", "--dry-run",
                          "--env-key", "other-key"])
    assert error.value.code == 1
    assert not (ledger.RUN_DIR / "plans.jsonl").exists()


def test_dry_run_end_to_end(capsys):
    assert t2_live_run.main(["--repo", "demo/repo", "--issue", "7", "--dry-run"]) == 0
    plans = journal("plans.jsonl")
    assert [row["action"] for row in plans if row["event"] == "plan"] == [
        "create_experiment", "kill_switch_on", "archive_variant",
    ]
    assert plans[0]["params"]["start"] is True
    assert plans[0]["params"]["traffic_budget"] == {"shoppers": 5000, "days": 14}
    assert plans[0]["params"]["power_plan"]["required_shoppers"] > 15_000
    assert plans[2]["params"]["flag"].endswith(plans[0]["id"])
    assert [row["id"] for row in plans if row["event"] == "approval"] == [
        plans[0]["id"], plans[2]["id"],
    ]
    timeline, = ledger.RUN_DIR.glob("t2-live-*.md")
    output = timeline.read_text()
    assert output.count("SDK readback") == 5
    assert "completed with control" in output
    assert "Cleanup proposal" in output
    assert "issuecomment-1" in output and "issuecomment-2" in output
    assert f"comment: approve {plans[0]['sha256'][:8]}" in capsys.readouterr().out


def test_staged_run_retries_each_approval_once(monkeypatch, capsys):
    from scripts.t2_dry_run import DryRun

    args = ["--repo", "demo/repo", "--issue", "7", "--dry-run"]
    approved_comments = DryRun.approved_comments
    checks = []
    approved = False

    def comments(self):
        checks.append(self.approval_plan)
        return approved_comments(self) if approved else []

    monkeypatch.setattr(DryRun, "approved_comments", comments)
    assert t2_live_run.main([*args, "--stage", "propose"]) == 0
    assert checks == []
    create, = journal("plans.jsonl")
    apply = [*args, "--stage", "apply", "--plan", create["sha256"][:8]]
    assert t2_live_run.main(apply) == 3
    assert checks == [create["sha256"][:8]]
    assert "not yet approved" in capsys.readouterr().out
    assert journal("plans.jsonl") == [create]

    approved = True
    assert t2_live_run.main(apply) == 0
    _, _, kill = journal("plans.jsonl")
    assert kill["action"] == "kill_switch_on"
    assert f"approve {kill['sha256'][:8]}" in capsys.readouterr().out
    assert t2_live_run.main(apply) == 0
    assert checks == [create["sha256"][:8]] * 2

    finish = [*args, "--stage", "kill", "--plan", kill["id"]]
    approved = False
    assert t2_live_run.main(finish) == 3
    assert checks[-1] == kill["id"]
    assert "not yet approved" in capsys.readouterr().out
    approved = True
    assert t2_live_run.main(finish) == 0
    assert t2_live_run.main(finish) == 0
    assert checks == [create["sha256"][:8]] * 2 + [kill["id"]] * 2
    timeline, = ledger.RUN_DIR.glob("t2-live-*.md")
    output = timeline.read_text()
    assert output.count("SDK readback") == 5
    assert output.count("completed with control") == 1
    state = json.loads((ledger.RUN_DIR / "t2-state.json").read_text())
    assert state["completed"] and state["timeline"] == timeline.name


def test_adopt_legacy_plan_with_six_hour_window(monkeypatch):
    args = ["--repo", "demo/repo", "--issue", "7", "--dry-run"]
    assert t2_live_run.main([*args, "--stage", "propose"]) == 0
    prepared, = journal("plans.jsonl")
    (ledger.RUN_DIR / "plans.jsonl").unlink()
    (ledger.RUN_DIR / "t2-state.json").unlink()
    proposed_at = ledger.now()
    old = ledger.create(prepared["action"], prepared["params"])
    with ledger.journal("audit.jsonl") as stream:
        ledger.append(stream, {"actor": t2_live_run.ACTOR, "tool": "propose_plan",
                               "result": {"plan_id": old.id}})
    monkeypatch.setattr(ledger, "now", lambda: proposed_at + timedelta(hours=5))
    assert t2_live_run.main([*args, "--stage", "apply", "--plan", old.id]) == 0
    kill = next(row for row in journal("plans.jsonl") if row.get("action") == "kill_switch_on")
    assert kill["ttl_seconds"] == 21_600
    monkeypatch.setattr(ledger, "now", lambda: proposed_at + timedelta(hours=11))
    with pytest.raises(ValueError, match="expired"):
        ledger.authorize(kill["id"], kill["sha256"], consume=False, actor=t2_live_run.ACTOR,
                         target=kill["params"]["target"])
