"""Binary visit choice and multinomial basket choice."""

from dataclasses import dataclass

import numpy as np
from scipy.special import expit

from . import config as c
from .population import Shopper

LOW, HIGH, MARGIN, PROMOTED = (np.array(column) for column in zip(
    *(category[1:] for category in c.CATEGORIES)
))


if c.CALIBRATION is not None:
    PRICE_QUANTILES = np.array(c.CALIBRATION["unit_price_quantiles"])
    CATEGORY_UNIT_PRICES = tuple(
        np.array(c.CALIBRATION["categories"][name]["unit_prices"])
        for name, *_ in c.CATEGORIES
    )


@dataclass(frozen=True)
class Basket:
    gross: float
    discount: float
    revenue: float
    margin: float
    items: int
    category_gross: tuple[float, ...] = ()


def visit_probability(shopper: Shopper, promo: str, day: int,
                      weather: float = 0, noise: float = 0) -> float:
    if promo == c.CONTROL:
        appeal = c.THRESHOLD_APPEAL * (1.0 if shopper.deal_type == "threshold" else 0.2)
    else:
        affinity = 1.0 if shopper.deal_type == "multibuy" else 0.2
        appeal = affinity * (c.MULTIBUY_APPEAL + c.HOUSEHOLD_APPEAL * (shopper.household_size - 1))
    utility = (
        shopper.visit_habit + c.DISTANCE_COEFFICIENT * shopper.distance_km
        + c.VISIT_PRICE_COEFFICIENT * shopper.price_sensitivity
        + c.DAY_EFFECTS[day % 7] + weather + noise + shopper.deal_proneness * appeal
    )
    return float(expit(utility))


def padding_probability(gross: float, proneness: float) -> float:
    gap = c.THRESHOLD - gross
    if 0 < gap < c.PADDING_WINDOW:
        return proneness * (1 - gap / c.PADDING_WINDOW)
    return 0.0


def choose_basket(shopper: Shopper, promo: str, rng: np.random.Generator) -> Basket:
    count = rng.poisson(c.BASE_ITEMS + c.ITEMS_PER_PERSON * shopper.household_size)
    if c.CALIBRATION is None:
        prices = rng.uniform(LOW, HIGH)
    else:
        prices = np.array([
            np.interp(draw, PRICE_QUANTILES, unit_prices)
            for draw, unit_prices in zip(rng.random(len(LOW)), CATEGORY_UNIT_PRICES)
        ])
    prices = np.round(prices, 2)
    utilities = np.asarray(shopper.affinities) + (
        c.CATEGORY_PRICE_COEFFICIENT * shopper.price_sensitivity * prices
    )
    weights = np.exp(utilities - utilities.max())
    probabilities = weights / weights.sum()
    quantities = rng.multinomial(count, probabilities)

    discount = 0.0
    if promo == c.CONTROL:
        gross = round(float(quantities @ prices), 2)
        proneness = shopper.deal_proneness * (1.0 if shopper.deal_type == "threshold" else 0.5)
        if rng.random() < padding_probability(gross, proneness):
            options = np.flatnonzero(prices >= c.THRESHOLD - gross - 1e-9)
            if options.size:
                available = probabilities[options]
                quantities[rng.choice(options, p=available / available.sum())] += 1
        if round(float(quantities @ prices), 2) >= c.THRESHOLD:
            discount = c.THRESHOLD_DISCOUNT
    else:
        affinity = 1.0 if shopper.deal_type == "multibuy" else 0.5
        extras = (PROMOTED & (quantities > 0)) & (
            rng.random(len(prices)) < c.MULTIBUY_UPTAKE * shopper.deal_proneness * affinity
        )
        quantities += extras
        discount = round(float(((quantities // 2) * PROMOTED) @ prices) * c.MULTIBUY_DISCOUNT, 2)

    gross = round(float(quantities @ prices), 2)
    return Basket(gross, discount, round(gross - discount, 2),
                  round(float(quantities @ (prices * MARGIN)) - discount, 2),
                  int(quantities.sum()), tuple(quantities * prices))
