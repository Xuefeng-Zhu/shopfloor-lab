import json
from dataclasses import replace
from itertools import product

import numpy as np
import pytest
from pandas.testing import assert_frame_equal
from scipy.special import logit

from shopfloor import behaviour, config as c
from shopfloor.assign import LocalAssigner
from shopfloor.population import PRICE_SENSITIVITY_MEDIAN, population
from shopfloor.simulate import simulate


@pytest.fixture
def table(monkeypatch):
    monkeypatch.delenv("SHOPFLOOR_BEHAVIOUR", raising=False)
    return behaviour.load_behaviour()


@pytest.fixture
def shopper():
    return population(1, np.random.default_rng(5))[0]


def test_load_behaviour(table, monkeypatch):
    assert table.model == "cloudflare:clef-flash"
    assert len(table.visit_shifts) == 162
    assert len(table.padding_curves) == 6
    assert len(table.bogo_rates) == 12
    monkeypatch.setenv("SHOPFLOOR_BEHAVIOUR", "data/behaviour/jev_choices.json")
    assert "Jev-Style-2B" in behaviour.load_behaviour().model
    monkeypatch.setenv("SHOPFLOOR_BEHAVIOUR", "none")
    assert behaviour.load_behaviour() is None


def test_fitted_scales_are_loaded():
    response = json.loads(c.CALIBRATION_PATH.read_text())["promo_response"]
    fitted = response["fitted_scales"]
    assert 0 <= behaviour.VISIT_SHIFT_SCALE == fitted["visit_shift"] <= 1
    if fitted["visit_shift"] == 0:
        assert response["campaign_lift"]["overall"]["trips_per_week"]["relative_lift"] <= 0
    assert 0 < behaviour.MULTIBUY_UPTAKE_SCALE == fitted["multibuy_uptake"] <= 1


def test_nearest_archetype_and_visit_shift(table, shopper, monkeypatch):
    monkeypatch.setattr(behaviour, "VISIT_SHIFT_SCALE", 0.25)
    shopper = replace(shopper, deal_type="other", price_sensitivity=PRICE_SENSITIVITY_MEDIAN,
                      household_size=3, distance_km=4.6)
    assert behaviour.visit_archetype(shopper) == ("neutral", "low", 2, 6)
    shopper = replace(shopper, deal_type="multibuy", price_sensitivity=PRICE_SENSITIVITY_MEDIAN + 0.01,
                      household_size=5, distance_km=2.5)
    assert behaviour.visit_archetype(shopper) == ("multibuy", "high", 4, 3)
    assert table.promo_shift(shopper, "none") == 0.0
    visit_rows = json.loads(behaviour.DEFAULT_TABLE.read_text())["visit"]
    probabilities = {
        row["promo"]: row["p"] for row in visit_rows
        if (row["deal"], row["sens"], row["hh"], row["dist"]) == ("multibuy", "high", 4, 3)
    }
    assert table.promo_shift(shopper, c.VARIANT) == pytest.approx(
        behaviour.VISIT_SHIFT_SCALE * (logit(probabilities[c.VARIANT]) - logit(probabilities["none"]))
    )


def test_padding_decreases_with_gap_inside_window(table, shopper):
    for deal, sensitivity in product(("threshold", "multibuy", "neutral"), (0.1, 2.0)):
        shopper = replace(shopper, deal_type=deal, price_sensitivity=sensitivity)
        probabilities = [
            table.padding_probability(shopper, gap, 0.8)
            for gap in np.linspace(0.001, c.PADDING_WINDOW + 1, 500)
        ]
        assert all(0 <= p <= 1 for p in probabilities)
        assert probabilities[0] > probabilities[-1] == 0
        assert np.all(np.diff(probabilities) <= 0)
        assert table.padding_probability(shopper, 0, 0.8) == 0


def test_bogo_category_fallback(table, shopper):
    shopper = replace(shopper, deal_type="multibuy", household_size=3)
    rates = table.bogo_rates[(*behaviour.segment(shopper), 4)]
    assert table.bogo_probability(shopper, "dairy") == rates["dairy"] * behaviour.MULTIBUY_UPTAKE_SCALE
    assert table.bogo_probability(shopper, "bakery") == pytest.approx(
        np.mean(list(rates.values())) * behaviour.MULTIBUY_UPTAKE_SCALE
    )


def test_simulation_with_behaviour_is_deterministic(table):
    first = simulate(300, 4, LocalAssigner(), seed=7)
    second = simulate(300, 4, LocalAssigner(), seed=7)
    assert first.visits.sum() > 0
    assert_frame_equal(first, second)
