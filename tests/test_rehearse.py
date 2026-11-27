from pathlib import Path

import pytest
import yaml

from shopfloor.rehearsal_config import load_config
from shopfloor.rehearse import decide

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "weekly_promo.yaml"


def test_example_config_is_valid():
    config = load_config(EXAMPLE)
    assert config.arms == ("control", "bogo_half")
    assert config.primary.column == "revenue"
    assert config.guardrails[0].tolerance == 0.01
    assert config.behaviour.model == "cloudflare:clef-flash"


@pytest.mark.parametrize(("field", "value", "message"), [
    ("variant_key", "control", "must be distinct"),
    ("primary", {"event": "typo", "direction": "increase"}, "event/aggregation pair"),
    ("offers", {"control": {"label": "Deal", "threshold": 50, "discount": 51},
                "bogo_half": {"label": "BOGO", "multibuy_discount": 0.5, "eligible": ["dairy"]}},
     r"offers\.control\.discount"),
    ("guardrails", [], "nonempty list"),
    ("mde", 0, "mde must be"),
    ("alpha", True, "alpha must be"),
    ("power", 1, "power must be"),
    ("behaviour_model", "missing.json", "Invalid behaviour_model"),
])
def test_invalid_config(tmp_path, field, value, message):
    config = yaml.safe_load(EXAMPLE.read_text())
    config["behaviour_model"] = str((EXAMPLE.parent / config["behaviour_model"]).resolve())
    config[field] = value
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config))
    with pytest.raises(ValueError, match=message):
        load_config(path)


def metric(lift, ci, direction="increase", tolerance=0):
    return {"estimate": {"lift": lift, "ci": ci}, "direction": direction,
            "tolerance": tolerance, "event": "gross_margin"}


@pytest.mark.parametrize(("primary", "guardrail", "powered", "verdict", "reason"), [
    (metric(0.05, [0.02, 0.08]), metric(0.01, [-0.005, 0.02], tolerance=0.01), True,
     "Run it live", "reaches the MDE"),
    (metric(0.05, [0, 0.10]), metric(0.02, [0, 0.04]), False,
     "Run it live (sized)", "underpowered"),
    (metric(0.02, [-0.01, 0.05]), metric(0, [0, 0]), False,
     "Redesign", "falls short"),
    (metric(0.05, [0, 0.10]), metric(-0.03, [-0.05, -0.01], tolerance=0.01), False,
     "Redesign", "breach"),
    (metric(0.05, [0.02, 0.08]), metric(-0.03, [-0.05, -0.01], tolerance=0.01), True,
     "Redesign", "breach"),
    (metric(0.001, [-0.01, 0.02]), metric(0, [0, 0]), True,
     "Don't bother", "below half"),
    (metric(0.02, [0.01, 0.03], direction="decrease"), metric(0, [0, 0]), True,
     "Don't bother", "unfavorable"),
    (metric(-0.05, [-0.08, -0.02], direction="decrease"),
     metric(0.005, [-0.01, 0.02], direction="decrease", tolerance=0.01), True,
     "Redesign", "breach"),
    (metric(0.02, [-0.01, 0.05]), metric(0, [0, 0]), True,
     "Redesign", "falls short"),
])
def test_verdict(primary, guardrail, powered, verdict, reason):
    decision, explanation = decide(primary, [guardrail], 0.03, powered)
    assert decision == verdict
    assert reason in explanation


def test_failed_instrumentation_or_srm_blocks_live_verdict():
    primary = metric(0.1, [0.08, 0.12])
    assert decide(primary, [], 0.03, True, instrumentation_pass=False)[0] == "Redesign"
    assert decide(primary, [], 0.03, True, srm_pass=False)[0] == "Redesign"


def test_flagsmith_instrumentation_counts_accepted_events(monkeypatch):
    import json
    from types import SimpleNamespace

    from shopfloor.rehearsal_backend import EVENTS, FlagsmithRehearsal

    hooks = {"response": []}
    exposures = []
    outcomes = []

    def identity_flags(identifier, traits):
        flag = SimpleNamespace(
            enabled=True, variant="control" if identifier.endswith("-one") else "bogo_half",
            experiment=SimpleNamespace(id=42, in_experiment=True),
        )
        return SimpleNamespace(get_flag=lambda key: flag)

    switch = SimpleNamespace(enabled=False)
    client = SimpleNamespace(
        get_environment_flags=lambda: SimpleNamespace(get_flag=lambda key: switch),
        _event_processor=SimpleNamespace(_session=SimpleNamespace(hooks=hooks)),
        get_identity_flags=identity_flags,
        track_exposure_event=lambda **kwargs: exposures.append(kwargs),
        track_event=lambda *args, **kwargs: outcomes.append((args, kwargs)),
    )
    monkeypatch.setenv("FLAGSMITH_ENVIRONMENT_ID", "dev")
    monkeypatch.setenv("FLAGSMITH_API_TOKEN", "fake-token")

    def get(url, **kwargs):
        assert "/environments/dev/" in url
        assert kwargs["headers"]["Authorization"] == "Token fake-token"
        if url.endswith("/experiments/42/"):
            body = {"metrics": [{"metric": i} for i in (1, 2, 3)]}
        else:
            assert url.endswith("/experiment-metrics/")
            body = [{"id": i, "definition": {"event": event}, "aggregation": agg}
                    for i, event, agg in [(1, "purchase", "sum"), (2, "gross_margin", "sum"),
                                          (3, "store_visit", "occurrence")]]
        return SimpleNamespace(status_code=200, json=lambda: body)

    monkeypatch.setattr("shopfloor.rehearsal_backend.requests.get", get)
    assigner = FlagsmithRehearsal(load_config(EXAMPLE), client)
    assert assigner.variant("one") == "control"
    assert assigner.variant("two") == "bogo_half"
    for event in EVENTS[1:]:
        assigner.track(event, "one")
    assert [event["value"] for event in exposures] == ["control", "bogo_half"]
    assert exposures[0]["identifier"] == outcomes[0][1]["identifier"]
    assert exposures[0]["identifier"].startswith("shopfloor-rehearsal-")

    response = SimpleNamespace(status_code=503, request=SimpleNamespace(
        body=json.dumps({"events": [{"event": event} for event in (*EVENTS, EVENTS[0])]}),
    ))
    counts = {"control": 1, "bogo_half": 1}
    hooks["response"][0](response)
    assert assigner.instrumentation(counts)["status"] == "failed"
    response.status_code = 202
    hooks["response"][0](response)
    result = assigner.instrumentation(counts)
    assert result["status"] == "passed"
    assert result["events_sent"] == dict(zip(EVENTS, (2, 1, 1, 1)))

    switch.enabled = True
    with pytest.raises(ValueError, match="kill switch"):
        assigner.variant("three")
    assert len(exposures) == 2
