"""Binary visit choice and multinomial basket choice."""

from dataclasses import dataclass

import numpy as np
from scipy.special import expit

from . import config as c
from .behaviour import BehaviourTable, baseline_padding_rate, load_behaviour
from .population import Shopper

CATEGORY_NAMES, LOW, HIGH, MARGIN, PROMOTED = (np.array(column) for column in zip(*c.CATEGORIES))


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
    padded_to_threshold: bool = False
    took_second_unit: bool = False


def visit_base_utility(shopper: Shopper) -> float:
    return (shopper.visit_habit + c.DISTANCE_COEFFICIENT * shopper.distance_km
            + c.VISIT_PRICE_COEFFICIENT * shopper.price_sensitivity)


def visit_probability(shopper: Shopper, promo: str, day: int,
                      weather: float = 0, noise: float = 0, *,
                      behaviour: BehaviourTable | None = None) -> float:
    if behaviour is None:
        behaviour = load_behaviour()
    if promo == "none":
        shift = 0.0
    elif behaviour is not None:
        shift = behaviour.promo_shift(shopper, promo)
    elif promo == c.CONTROL:
        appeal = c.THRESHOLD_APPEAL * (1.0 if shopper.deal_type == "threshold" else 0.2)
        shift = shopper.deal_proneness * appeal
    else:
        affinity = 1.0 if shopper.deal_type == "multibuy" else 0.2
        appeal = affinity * (c.MULTIBUY_APPEAL + c.HOUSEHOLD_APPEAL * (shopper.household_size - 1))
        shift = shopper.deal_proneness * appeal
    utility = (
        visit_base_utility(shopper) + c.DAY_EFFECTS[day % 7] + weather + noise + shift
    )
    return float(expit(utility))


def padding_probability(gross: float, proneness: float) -> float:
    return baseline_padding_rate(c.THRESHOLD - gross, proneness)


def category_probabilities(affinities, price_sensitivity, prices):
    utilities = np.asarray(affinities) + c.CATEGORY_PRICE_COEFFICIENT * price_sensitivity * prices
    weights = np.exp(utilities - utilities.max(axis=-1, keepdims=True))
    return weights / weights.sum(axis=-1, keepdims=True)


def choose_basket(shopper: Shopper, promo: str, rng: np.random.Generator,
                  promo_config: dict = c.PROMO_CONFIG, *,
                  behaviour: BehaviourTable | None = None) -> Basket:
    mean = c.BASE_ITEMS + c.ITEMS_PER_PERSON * shopper.household_size
    if c.BASKET_OVERDISPERSION is not None:
        # Apply the mean-one household factor to units beyond the required first unit.
        extra = (mean - 1) * shopper.basket_scale
        if c.BASKET_OVERDISPERSION:
            shape = 1 / c.BASKET_OVERDISPERSION
            count = 1 + rng.negative_binomial(shape, shape / (shape + extra))
        else:
            count = 1 + rng.poisson(extra)
    else:
        count = rng.poisson(mean)
    if c.CALIBRATION is None:
        prices = rng.uniform(LOW, HIGH)
    else:
        prices = np.array([
            np.interp(draw, PRICE_QUANTILES, unit_prices)
            for draw, unit_prices in zip(rng.random(len(LOW)), CATEGORY_UNIT_PRICES)
        ])
    prices = np.round(prices, 2)
    probabilities = category_probabilities(shopper.affinities, shopper.price_sensitivity, prices)
    quantities = rng.multinomial(count, probabilities)

    if behaviour is None:
        behaviour = load_behaviour()
    offer = promo_config.get(promo, {})
    discount = 0.0
    padded_to_threshold = False
    took_second_unit = False
    if "threshold" in offer:
        threshold = offer["threshold"]
        gross = round(float(quantities @ prices), 2)
        proneness = shopper.deal_proneness * (1.0 if shopper.deal_type == "threshold" else 0.5)
        probability = (
            baseline_padding_rate(threshold - gross, proneness) if behaviour is None
            else behaviour.padding_probability(shopper, threshold - gross, proneness)
        )
        if rng.random() < probability:
            options = np.flatnonzero(prices >= threshold - gross - 1e-9)
            if options.size:
                available = probabilities[options]
                quantities[rng.choice(options, p=available / available.sum())] += 1
                padded_to_threshold = round(float(quantities @ prices), 2) >= threshold
        if round(float(quantities @ prices), 2) >= threshold:
            discount = offer["discount"]
    elif "multibuy_discount" in offer:
        promoted = PROMOTED if promo_config is c.PROMO_CONFIG else np.isin(CATEGORY_NAMES, offer["eligible"])
        if behaviour is None:
            affinity = 1.0 if shopper.deal_type == "multibuy" else 0.5
            eligible = promoted & (quantities > 0)
            uptake = c.MULTIBUY_UPTAKE * shopper.deal_proneness * affinity
        else:
            eligible = promoted & (quantities == 1)
            uptake = [
                behaviour.bogo_probability(shopper, category) if candidate else 0.0
                for category, candidate in zip(CATEGORY_NAMES, eligible)
            ]
        extras = eligible & (rng.random(len(prices)) < uptake)
        took_second_unit = bool(np.any(extras & (quantities % 2 == 1)))
        quantities += extras
        discount = round(float(((quantities // 2) * promoted) @ prices) * offer["multibuy_discount"], 2)

    gross = round(float(quantities @ prices), 2)
    if "percent_off" in offer:
        eligible = np.isin(CATEGORY_NAMES, offer.get("eligible", CATEGORY_NAMES))
        discount = round(float((quantities * eligible) @ prices) * offer["percent_off"], 2)
    return Basket(gross, discount, round(gross - discount, 2),
                  round(float(quantities @ (prices * MARGIN)) - discount, 2),
                  int(quantities.sum()), tuple(quantities * prices),
                  padded_to_threshold, took_second_unit)
