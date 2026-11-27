from dataclasses import replace
import json
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.stats import ttest_ind

from shopfloor import config as c
from shopfloor.analysis import readout, sample_ratio
from shopfloor.assign import FlagsmithAssigner, LocalAssigner
from shopfloor.choice import padding_probability, visit_probability
from shopfloor.population import population
from shopfloor.power import required_per_arm
from shopfloor.simulate import simulate, write_run


def test_higher_price_sensitivity_reduces_visit_probability(monkeypatch):
    monkeypatch.setenv("SHOPFLOOR_BEHAVIOUR", "none")
    shopper = population(1, np.random.default_rng(5))[0]
    sensitive = replace(shopper, price_sensitivity=shopper.price_sensitivity + 1)
    for promo in (c.CONTROL, c.VARIANT):
        assert visit_probability(sensitive, promo, 2) < visit_probability(shopper, promo, 2)


def test_padding_is_local_to_threshold():
    assert padding_probability(38, 1) == 0
    assert 0 < padding_probability(40, 1) < padding_probability(49, 1)
    assert padding_probability(50, 1) == 0
    assert padding_probability(51, 1) == 0


def test_local_assignment_is_stable_and_balanced():
    ids = [f"shopper-{index:05d}" for index in range(1, 5001)]
    first, second = LocalAssigner(), LocalAssigner()
    assignments = [first.variant(identifier) for identifier in ids]
    assert assignments == [second.variant(identifier) for identifier in ids]
    assert 0.47 < assignments.count(c.CONTROL) / len(ids) < 0.53


@pytest.fixture(scope="module")
def aa():
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("SHOPFLOOR_BEHAVIOUR", "none")
        return simulate(3000, 14, LocalAssigner(), "aa", 7)


def test_aa_revenue_and_power(aa):
    baseline = aa.loc[aa.variant == c.CONTROL, "revenue"]
    treatment = aa.loc[aa.variant == c.VARIANT, "revenue"]
    assert ttest_ind(baseline, treatment, equal_var=False).pvalue > c.ALPHA
    assert required_per_arm(aa.revenue, 0.03) > required_per_arm(aa.revenue, 0.06)


@pytest.mark.skipif(c.CALIBRATION is None, reason="Complete Journey calibration is absent")
def test_calibrated_control_matches_complete_journey(aa):
    targets = c.CALIBRATION["targets"]
    visits = aa.visits.sum()
    assert aa.visits.mean() / 2 == pytest.approx(targets["trips_per_week"], rel=0.15)
    assert aa["items"].sum() / visits == pytest.approx(targets["items_per_trip"], rel=0.15)
    assert aa.revenue.sum() / visits == pytest.approx(targets["spend_per_trip"]["mean"], rel=0.15)


@pytest.fixture(scope="module")
def ab():
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("SHOPFLOOR_BEHAVIOUR", "none")
        return simulate(c.RUN_SHOPPERS, c.RUN_DAYS, LocalAssigner(), "ab", 7)


@pytest.mark.skipif(c.CALIBRATION is not None, reason="Revenue band was fitted to the synthetic baseline")
def test_uncalibrated_ab_revenue_lift_stays_in_synthetic_band(ab):
    revenue = ab.groupby("variant")["revenue"].mean()
    assert 0.04 <= revenue[c.VARIANT] / revenue[c.CONTROL] - 1 <= 0.06


def test_ab_readout_recovers_model_direction(ab, tmp_path):
    frame = ab
    assert 0 < len(frame) < c.RUN_SHOPPERS
    assert frame.shopper_id.is_unique
    assert (frame.loc[frame.visits == 0, ["revenue", "margin", "items"]] == 0).all().all()
    folder = write_run(frame, c.RUN_SHOPPERS, c.RUN_DAYS, "ab", 7, "local", tmp_path)
    report = readout(folder)
    means = frame.assign(visit_rate=frame.visits / c.RUN_DAYS,
                         visit_occurrence=frame.visits > 0).groupby("variant").mean(numeric_only=True)
    for metric, direction in c.EXPECTED_DIRECTIONS.items():
        difference = means.loc[c.VARIANT, metric] - means.loc[c.CONTROL, metric]
        expected = "higher" if direction > 0 else "lower"
        comparison = "matches" if difference * direction > 0 else "differs"
        line = next(line for line in report.splitlines() if line.startswith(f"{metric} "))
        assert line.endswith(f"{expected} ({comparison})")
    assert "Margin guardrail (1% tolerance) fail" in report
    assert "Decision does not meet preregistered thresholds" in report


def test_sample_ratio_mismatch():
    assert sample_ratio((500, 500)) == 1
    assert sample_ratio((650, 350)) < c.ALPHA


class FakeFlagsmith:
    def __init__(self):
        self.calls = []
        self.flags = {
            "promo_kill_switch": SimpleNamespace(enabled=False),
            "promo_config": SimpleNamespace(enabled=True, value=json.dumps(c.PROMO_CONFIG)),
        }

    def get_environment_flags(self):
        return SimpleNamespace(get_flag=self.flags.__getitem__)

    def get_experiment_flag(self, feature_name, identifier, traits=None):
        self.calls.append(("exposure", feature_name, identifier, traits))
        return SimpleNamespace(enabled=True, value=c.VARIANT,
                               experiment=SimpleNamespace(in_experiment=True, id=123))

    def track_event(self, event, identifier, value):
        self.calls.append((event, identifier, value))

    def flush_events(self):
        self.calls.append(("flush",))

    def close(self):
        self.calls.append(("close",))


def test_flagsmith_assignment_and_events_without_network():
    client = FakeFlagsmith()
    assigner = FlagsmithAssigner(client)
    identifier = "shopper-00001"
    assert assigner.variant(identifier, {"household_size": 4}) == c.VARIANT
    assert assigner.variant(identifier) == c.VARIANT
    assigner.track("store_visit", identifier)
    assigner.track("purchase", identifier, 35.50)
    assigner.track("gross_margin", identifier, 10.30)
    assigner.close()
    assert client.calls == [
        ("exposure", c.FEATURE, identifier, {"household_size": 4}),
        ("store_visit", identifier, None),
        ("purchase", identifier, 35.50),
        ("gross_margin", identifier, 10.30),
        ("flush",),
        ("close",),
    ]

def test_kill_switch_disables_control_mechanics_even_in_aa(tmp_path):
    client = FakeFlagsmith()
    client.flags["promo_kill_switch"].enabled = True
    assigner = FlagsmithAssigner(client)
    baskets = []
    frame = simulate(100, 3, assigner, "aa", on_visit=lambda _, __, basket: baskets.append(basket))
    assert baskets and all(basket.discount == 0 for basket in baskets)
    assert set(frame.variant) == {"none"}
    assert client.calls == [("flush",), ("close",)]
    run = write_run(frame, 100, 3, "aa", 7, "flagsmith", tmp_path)
    metadata = json.loads((run / "summary.json").read_text())
    assert metadata["exposed"] == 0
    assert metadata["kill_switch"] is True


def test_remote_promo_config_used_in_baskets_and_metadata(tmp_path):
    client = FakeFlagsmith()
    client.flags["promo_config"].value = json.dumps({
        **c.PROMO_CONFIG,
        c.VARIANT: {"label": "Updated offer", "multibuy_discount": 0.5, "eligible": []},
    })
    baskets = []
    frame = simulate(100, 3, FlagsmithAssigner(client),
                     on_visit=lambda _, __, basket: baskets.append(basket))
    assert baskets and all(basket.discount == 0 and not basket.took_second_unit for basket in baskets)
    run = write_run(frame, 100, 3, "ab", 7, "flagsmith", tmp_path)
    metadata = json.loads((run / "summary.json").read_text())
    assert metadata["promo_config"][c.VARIANT]["label"] == "Updated offer"
    assert len(metadata["promo_config_hash"]) == 64
    assert metadata["experiment_id"] == 123
    exposure = next(event for event in client.calls if event[0] == "exposure")
    assert exposure[3].keys() == {"household_size", "deal_type", "price_band", "distance_band"}
