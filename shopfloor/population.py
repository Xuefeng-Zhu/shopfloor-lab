"""Generate repeatable synthetic shopper identities and preferences."""

from dataclasses import dataclass

import numpy as np

from .config import (
    BASELINE_AFFINITIES, DEAL_PRONENESS_BETA, HOUSEHOLD_SIZE_PROBABILITIES,
    VISIT_HABIT_MEAN, VISIT_HABIT_SD,
)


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


def population(size: int, rng: np.random.Generator, *,
               deal_beta: tuple[float, float] = DEAL_PRONENESS_BETA) -> list[Shopper]:
    shoppers = []
    for index in range(1, size + 1):
        income = int(rng.choice(3, p=(0.28, 0.49, 0.23)))
        shoppers.append(Shopper(
            id=f"shopper-{index:05d}",
            distance_km=float(rng.lognormal(1.10, 0.78)),
            household_size=int(rng.choice(5, p=HOUSEHOLD_SIZE_PROBABILITIES)) + 1,
            income_band=("low", "middle", "high")[income],
            price_sensitivity=float(rng.lognormal(0.20 - 0.30 * income, 0.28)),
            deal_proneness=float(rng.beta(*deal_beta)),
            deal_type="threshold" if rng.random() < 0.47 else "multibuy",
            visit_habit=float(rng.normal(VISIT_HABIT_MEAN, VISIT_HABIT_SD)),
            affinities=tuple(rng.normal(BASELINE_AFFINITIES, 0.85)),
        ))
    return shoppers
