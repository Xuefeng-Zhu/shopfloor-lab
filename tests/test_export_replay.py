import json

import pytest

from shopfloor import config as c
from shopfloor.assign import LocalAssigner
from shopfloor.export_replay import export_replay
from shopfloor.simulate import simulate


def test_export_replay_tiny_offline_run(tmp_path):
    out = tmp_path / "replay.json"
    export_replay(out, sample=4, shoppers=40, days=3, seed=7)
    replay = json.loads(out.read_text())

    assert replay["feature"] == c.FEATURE
    assert replay["days"] == 3
    assert replay["backend"] == "local"
    assert replay["arms"].keys() == {c.CONTROL, c.VARIANT}
    frame = simulate(40, 3, LocalAssigner(), seed=7)
    for key, arm in replay["arms"].items():
        assert arm["promo"]
        assert len(arm["shoppers"]) == 4
        assert len(arm["daily"]) == 3
        for shopper in arm["shoppers"]:
            assert {"variant", "distance_km", "household_size", "deal_type"} <= shopper.keys()
            assert shopper["home"].keys() == {"x", "y"}
            assert len(shopper["events"]) == 3
            for event in shopper["events"]:
                assert event.keys() == {"visited", "items", "padded_to_threshold",
                                        "took_second_unit", "revenue", "margin"}
        fields = {"exposed", "visits", "revenue", "margin"}
        for day in arm["daily"]:
            assert fields <= day.keys()
            assert day["cumulative"].keys() == fields
        final = arm["daily"][-1]["cumulative"]
        assert final["exposed"] > len(arm["shoppers"])
        assert final["visits"] == sum(day["visits"] for day in arm["daily"])
        cohort = frame[frame["variant"] == key]
        assert final["exposed"] == len(cohort)
        for metric in ("visits", "revenue", "margin"):
            assert final[metric] == pytest.approx(cohort[metric].sum())

    result = replay["analysis"]
    assert {"revenue", "margin"} <= result["lifts"].keys()
    assert len(result["revenue_ci"]) == 2
    assert 0 <= result["srm_p"] <= 1
    assert isinstance(result["margin_guardrail"]["passed"], bool)
    assert result["decision"] in {"Ship", "Don't ship"}
