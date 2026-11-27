"""Generate repeatable synthetic shopper identities and preferences."""

from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import brentq
from scipy.special import ndtr

from .config import (
    BASELINE_AFFINITIES, BASKET_SCALE_LOG_SD, CATEGORY_AFFINITY_LOG_SD,
    DEAL_PRONENESS_BETA, HOUSEHOLD_SIZE_PROBABILITIES,
    VISIT_HABIT_MEAN, VISIT_HABIT_SD,
)


INCOME_PROBABILITIES = (0.28, 0.49, 0.23)
PRICE_SENSITIVITY_LOG_MEANS = tuple(0.20 - 0.30 * income for income in range(3))
PRICE_SENSITIVITY_LOG_SD = 0.28

# Solve for the median of the population's mixture of lognormal distributions.
PRICE_SENSITIVITY_MEDIAN = np.exp(brentq(
    lambda x: np.dot(INCOME_PROBABILITIES, ndtr(
        (x - np.asarray(PRICE_SENSITIVITY_LOG_MEANS)) / PRICE_SENSITIVITY_LOG_SD
    )) - 0.5,
    min(PRICE_SENSITIVITY_LOG_MEANS), max(PRICE_SENSITIVITY_LOG_MEANS),
))


@dataclass(frozen=True)
class Shopper:
    id: str
    distance_km: float
    household_size: int
    income_band: str
    price_sensitivity: float
    deal_proneness: float
    deal_type: str
    visit_habit: float
    affinities: tuple[float, ...]
    basket_scale: float = 1.0


def population(size: int, rng: np.random.Generator, *,
               deal_beta: tuple[float, float] = DEAL_PRONENESS_BETA,
               size_probabilities=HOUSEHOLD_SIZE_PROBABILITIES,
               habit_mean=VISIT_HABIT_MEAN, habit_sd=VISIT_HABIT_SD,
               affinities=BASELINE_AFFINITIES, affinity_log_sd=CATEGORY_AFFINITY_LOG_SD,
               basket_scale_log_sd=BASKET_SCALE_LOG_SD) -> list[Shopper]:
    shoppers = []
    for index in range(1, size + 1):
        income = int(rng.choice(3, p=INCOME_PROBABILITIES))
        shoppers.append(Shopper(
            id=f"shopper-{index:05d}",
            distance_km=float(rng.lognormal(1.10, 0.78)),
            household_size=int(rng.choice(5, p=size_probabilities)) + 1,
            income_band=("low", "middle", "high")[income],
            price_sensitivity=float(rng.lognormal(
                PRICE_SENSITIVITY_LOG_MEANS[income], PRICE_SENSITIVITY_LOG_SD
            )),
            deal_proneness=float(rng.beta(*deal_beta)),
            deal_type="threshold" if rng.random() < 0.47 else "multibuy",
            visit_habit=float(rng.normal(habit_mean, habit_sd)),
            affinities=tuple(rng.normal(affinities, affinity_log_sd)),
        ))
    if basket_scale_log_sd:
        scales = rng.lognormal(-0.5 * basket_scale_log_sd ** 2, basket_scale_log_sd, size)
        shoppers = [replace(shopper, basket_scale=float(scale))
                    for shopper, scale in zip(shoppers, scales)]
    return shoppers


def shopper_traits(shopper: Shopper) -> dict:
    return {
        "household_size": shopper.household_size,
        "deal_type": shopper.deal_type,
        "price_band": "low" if shopper.price_sensitivity < PRICE_SENSITIVITY_MEDIAN else "high",
        "distance_band": "near" if shopper.distance_km < 2 else
                         "mid" if shopper.distance_km < 5 else "far",
    }
