import pytest

from scripts.reconcile import compare, rows


def test_reconcile_uses_metric_denominator_and_signed_remote_differences():
    local = {
        "flag_key": "weekly_promo", "control_key": "control", "variant_key": "variant",
        "instrumentation": {"experiment_id": 956},
        "srm": {"counts": {"control": 8, "variant": 8}, "p": 1.0},
        "primary": {"event": "purchase", "estimate": {
            "control_mean": 10.0, "variant_mean": 12.0, "lift": 0.20, "ci": [-0.05, 0.45],
        }},
        "guardrails": [], "secondary": [],
    }
    snapshot = {"results": {"as_of": "test", "is_final": True, "payload": {
        "exposures_timeseries": {"points": [
            {"new_identities": {"control": 5, "variant": 4}},
            {"new_identities": {"control": 5, "variant": 4}},
        ]},
        "metrics": [{
            "metric_id": 954,
            "variants": {"control": {"n": 9, "sum": 99}, "variant": {"n": 8, "sum": 110}},
            "inference": {"variant": {"lift": 0.25, "ci_low": 0.01, "ci_high": 0.51}},
        }],
    }}}
    quantities = {name: (before, after) for name, before, after in rows(local, snapshot)}
    assert quantities["Exposures"] == ((8, 8), (10, 8))
    assert quantities["50/50 SRM p (Pearson)"][1][0] == pytest.approx(0.6373519)
    assert quantities["purchase mean"] == ((10.0, 12.0), (11.0, 13.75))
    assert "+5.000pp [+6.000, +6.000]" in compare(local, snapshot)
