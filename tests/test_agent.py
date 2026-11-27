import json
from dataclasses import asdict
from datetime import timedelta
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from shopfloor.agent import cli, ledger, llm, tools
from shopfloor.cli import app


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(ledger, "RUN_DIR", tmp_path)
    monkeypatch.setenv("FLAGSMITH_ENVIRONMENT_ID", "dev")
    monkeypatch.setenv("FLAGSMITH_API_TOKEN", "fake")
    monkeypatch.setenv("FLAGSMITH_ADMIN_API_URL", "https://flags.example/api/v1")
    monkeypatch.setenv("FLAGSMITH_PROJECT_ID", "56693")

    def no_network(*args, **kwargs):
        pytest.fail("Unexpected HTTP call")

    monkeypatch.setattr("shopfloor.agent.admin.requests.request", no_network)


def rows(name):
    return [json.loads(line) for line in (ledger.RUN_DIR / name).read_text().splitlines()]


def mock_http(monkeypatch, replies):
    calls = []

    def request(method, url, *, json, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Token fake"
        expected, suffix, result = replies[len(calls)]
        assert method == expected and url.endswith(suffix)
        calls.append((method, url, json))
        return SimpleNamespace(status_code=200, content=b"{}", json=lambda: result)

    monkeypatch.setattr("shopfloor.agent.admin.requests.request", request)
    return calls


def test_canonical_plan_and_refusals(monkeypatch):
    plan = tools.propose_plan("kill_switch_on", {})
    data = asdict(plan)
    assert data.pop("sha256") == ledger.digest(dict(reversed(list(data.items()))))
    with pytest.raises(ValueError, match="hash"):
        tools.apply(plan.id, "bad", confirm=True)
    assert tools.apply(plan.id, plan.sha256)["dry_run"]
    assert [row["event"] for row in rows("plans.jsonl")] == ["plan"]

    monkeypatch.setenv("FLAGSMITH_ENVIRONMENT_ID", "production")
    with pytest.raises(ValueError, match="target"):
        tools.apply(plan.id, plan.sha256, confirm=True)
    monkeypatch.setenv("FLAGSMITH_ENVIRONMENT_ID", "dev")
    later = ledger.now() + timedelta(minutes=31)
    monkeypatch.setattr(ledger, "now", lambda: later)
    with pytest.raises(ValueError, match="expired"):
        tools.apply(plan.id, plan.sha256, confirm=True)
    audit = rows("audit.jsonl")
    assert [row["result"]["status"] for row in audit] == ["ok", "error", "ok", "error", "error"]
    assert audit[-1]["actor"] == "local"
    assert audit[-1]["tool"] == "apply"
    assert audit[-1]["args"]["approval_hash"] == "[redacted]"
    assert audit[-1]["ts"]


def test_confirm_consumes_before_write(monkeypatch):
    calls = mock_http(monkeypatch, [
        ("GET", "/features/?search=promo_kill_switch", [{"name": "promo_kill_switch", "id": 5}]),
        ("GET", "/featurestates/?feature=5", [
            {"id": 7, "feature": 5, "identity": None, "feature_segment": None},
        ]),
        ("PATCH", "/featurestates/7/", {}),
    ])
    plan = tools.propose_plan("kill_switch_on", {})
    assert tools.apply(plan.id, plan.sha256, confirm=True)["enabled"]
    assert calls[-1][2] == {"enabled": True}
    with pytest.raises(ValueError, match="used"):
        tools.apply(plan.id, plan.sha256, confirm=True)
    assert [row["event"] for row in rows("plans.jsonl")] == ["plan", "approval"]


def test_create_preserves_candidate_and_start_requires_new_hash(monkeypatch):
    config, = json.loads(llm.Stub().generate("goal", 1))
    original = tools.propose_plan("create_experiment", {"config": config, "goal": "goal"})
    replacement = tools.apply(original.id, original.sha256, confirm=True, start=True)["replacement_plan"]
    with pytest.raises(ValueError, match="hash"):
        tools.apply(replacement["id"], original.sha256, confirm=True)
    calls = mock_http(monkeypatch, [
        ("POST", "/features/", {"id": 7, "name": "created"}),
        ("POST", "/features/7/mv-options/", {"key": "treatment", "id": 12}),
        ("POST", "/experiments/", {"id": 9, "status": "created"}),
        ("POST", "/experiments/9/start/", {"id": 9, "status": "running"}),
    ])
    assert tools.apply(replacement["id"], replacement["sha256"], confirm=True)["status"] == "running"
    assert json.loads(calls[1][2]["string_value"]) == config["offers"]["treatment"]
    assert json.loads(calls[2][2]["hypothesis"])["rehearsal"] == config


def test_watch_proposes_without_applying(monkeypatch):
    mock_http(monkeypatch, [
        ("POST", "/experiments/42/results/refresh/", {}),
        ("GET", "/experiments/42/results/", {"hypothesis": "", "results": {"payload": {"metrics": [
            {"metric_id": 955, "inference": {"bogo_half": {"ci_low": -0.02}}},
        ]}}}),
    ])
    result = CliRunner().invoke(app, ["agent", "watch", "--experiment", "42"])
    assert result.exit_code == 0, result.output
    assert "Approval command" in result.output
    plan, = rows("plans.jsonl")
    assert plan["action"] == "kill_switch_on"
    assert plan["params"]["experiment_id"] == 42


def test_ship_proposes_archive(monkeypatch):
    mock_http(monkeypatch, [("POST", "/experiments/42/complete/", {"status": "completed"})])
    plan = tools.propose_plan("ship_winner", {"experiment_id": 42, "winner": "control"})
    result = tools.apply(plan.id, plan.sha256, confirm=True)
    assert result["archive_plan"]["action"] == "archive_variant"
    assert result["archive_plan"]["params"]["loser"] == "variant"


def report(verdict, primary, margin):
    return {
        "primary": {"direction": "increase", "estimate": {"lift": primary}},
        "guardrails": [{"direction": "increase", "tolerance": 0.01,
                        "estimate": {"ci": [margin, 0.2]}}],
        "verdict": verdict, "reason": "Example",
    }


def test_rank_checks_verdict_guardrail_then_lift():
    results = [
        ("Redesign", 0.3, 0.0),
        ("Run it live", 0.5, -0.02),
        ("Run it live", 0.1, 0.02),
        ("Run it live", 0.2, 0.01),
        ("Don't bother", 0.03, 0.01),
    ]
    candidates = [cli.Candidate(i, {}, report(*metrics)) for i, metrics in enumerate(results)]
    assert [row.index for row in cli.rank(candidates)] == [3, 2, 1, 0, 4]


def test_candidate_validation_preserves_guardrail():
    config, = json.loads(llm.Stub().generate("goal", 1))
    cli.validate_candidate(config)
    config["guardrails"][0]["tolerance"] = 0.5
    with pytest.raises(ValueError, match="preregistration"):
        cli.validate_candidate(config)
    config["offers"]["treatment"]["threshold"] = -50
    with pytest.raises(ValueError, match="threshold"):
        cli.validate_candidate(config)


@pytest.mark.parametrize("verdict", ["Run it live", "Run it live (sized)"])
def test_stub_cli_rehearses_each_and_plans_only_survivor(monkeypatch, verdict):
    sizing = {"required_shoppers": 100_000, "required_days": 112}

    def run_report(config, backend, shoppers, days, seed):
        assert (backend, shoppers, days, seed) == ("offline", 15_000, 14, 7)
        if config.offers["treatment"]["threshold"] == 41:
            return {**report(verdict, 0.05, -0.008), "power_plan": sizing}
        return report("Redesign", 0.1, -0.03)

    monkeypatch.setattr(tools, "run_report", run_report)
    result = CliRunner().invoke(app, ["agent", "--model", "stub", "--goal", "goal", "--candidates", "3"])
    assert result.exit_code == 0, result.output
    plan, = rows("plans.jsonl")
    assert plan["action"] == "create_experiment"
    assert plan["params"]["config"]["offers"]["treatment"]["threshold"] == 41
    assert plan["params"].get("power_plan") == (sizing if verdict.endswith("(sized)") else None)
    assert plan["sha256"] in result.output
    assert [row["tool"] for row in rows("audit.jsonl")] == ["rehearse"] * 3 + ["propose_plan"]


def test_archive_applies_retirement_after_completed_rollout(monkeypatch):
    state = {
        "id": 7, "feature": 5, "identity": None, "feature_segment": None,
        "multivariate_feature_state_values": [
            {"multivariate_feature_option": 12, "percentage_allocation": 50},
        ],
    }
    calls = mock_http(monkeypatch, [
        ("GET", "/experiments/42/", {
            "status": "completed", "rollout_decision": "variant", "rollout_variant": 12,
            "feature": {"id": 5},
        }),
        ("GET", "/featurestates/?feature=5", [state]),
        ("PATCH", "/features/featurestates/7/", {}),
    ])
    plan = tools.propose_plan("archive_variant", {"experiment_id": 42, "loser": "control"})
    assert tools.apply(plan.id, plan.sha256, confirm=True)["archived_arm"] == "control"
    assert calls[-1][2]["multivariate_feature_state_values"] == [
        {"multivariate_feature_option": 12, "percentage_allocation": 100},
    ]


def test_mcp_requires_human_hash_even_when_tool_argument_is_valid():
    import asyncio

    from shopfloor.agent.mcp_server import HumanApproval, approve_and_apply

    class Client:
        async def elicit(self, message, schema):
            assert schema is HumanApproval
            assert plan.sha256 in message
            return SimpleNamespace(action="accept", data=HumanApproval(approval_hash="wrong"))

    plan = tools.propose_plan("kill_switch_on", {})
    with pytest.raises(ValueError, match="human-entered hash"):
        asyncio.run(approve_and_apply(plan.id, plan.sha256, Client()))
    assert [row["event"] for row in rows("plans.jsonl")] == ["plan"]


def test_experiment_results_still_reads_during_refresh_cooldown(monkeypatch):
    methods = []

    def request(method, url, **kwargs):
        methods.append(method)
        if method == "POST":
            assert url.endswith("/experiments/7/results/refresh/")
            return SimpleNamespace(status_code=429)
        assert url.endswith("/experiments/7/results/")
        return SimpleNamespace(status_code=200, content=b"{}", json=lambda: {"results": None})

    monkeypatch.setattr("shopfloor.agent.admin.requests.request", request)
    assert tools.experiment_results(7) == {"results": None, "refresh_http_status": 429}
    assert methods == ["POST", "GET"]


@pytest.mark.parametrize("source", ["stdin", "operator-file"])
def test_cli_approves_with_operator_input(monkeypatch, tmp_path, source):
    calls = mock_http(monkeypatch, [
        ("GET", "/features/?search=promo_kill_switch", [{"name": "promo_kill_switch", "id": 5}]),
        ("GET", "/featurestates/?feature=5", [
            {"id": 7, "feature": 5, "identity": None, "feature_segment": None},
        ]),
        ("PATCH", "/featurestates/7/", {}),
    ])
    plan = tools.propose_plan("kill_switch_on", {})
    args = ["agent", "approve", plan.id, "--apply"]
    supplied = f"{plan.sha256}\n"
    if source == "operator-file":
        approval = tmp_path / "operator-approval"
        approval.write_text(supplied)
        args.extend(["--demo-approver", str(approval)])
        supplied = ""
    result = CliRunner().invoke(app, args, input=supplied)
    assert result.exit_code == 0, result.output
    assert ("Type the plan SHA-256" in result.output) == (source == "stdin")
    assert calls[-1][2] == {"enabled": True}


def test_cli_refuses_argument_hash_and_missing_operator_file(tmp_path):
    plan = tools.propose_plan("kill_switch_on", {})
    args = ["agent", "approve", plan.id, "--apply"]
    for result in (
        CliRunner().invoke(app, [*args, plan.sha256]),
        CliRunner().invoke(app, [*args, "--demo-approver", str(tmp_path / "missing")]),
        CliRunner().invoke(app, args, input="bad\n"),
    ):
        assert result.exit_code != 0
    assert [row["event"] for row in rows("plans.jsonl")] == ["plan"]
