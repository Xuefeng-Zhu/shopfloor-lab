import json
from pathlib import Path

import pytest


def test_holdout_keys_if_present():
    path = Path(__file__).resolve().parents[1] / "data" / "holdout.json"
    if not path.is_file():
        pytest.skip("Holdout aggregates have not been generated.")
    report = json.loads(path.read_text())
    assert {
        "day_ranges", "simulation", "train_data", "test_data", "simulated",
        "relative_error", "visit_probability_stability",
    } <= report.keys()
    for split in ("train_data", "test_data", "simulated"):
        stats = report[split]
        assert {
            "trips_per_week", "items_per_trip", "spend_per_trip",
            "category_spend_shares", "day_of_week_trip_shares", "deal_share_mean",
        } <= stats.keys()
        assert {"mean", "median", "p10", "p90"} <= stats["spend_per_trip"].keys()
        assert len(stats["category_spend_shares"]) == 8
        assert len(stats["day_of_week_trip_shares"]) == 7
    assert {"sim_vs_test", "train_vs_test"} <= report["relative_error"].keys()
    assert {"pearson_r", "households"} <= report["visit_probability_stability"].keys()
