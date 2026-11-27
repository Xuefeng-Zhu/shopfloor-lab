"""Enroll a catchment cohort and record shopper-level outcomes."""

import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as c
from .assign import Assigner
from .choice import Basket, choose_basket, visit_probability
from .population import population

COLUMNS = ["shopper_id", "variant", "visits", "revenue", "margin", "items"]


def simulate(shoppers: int, days: int, assigner: Assigner, mode: str = "ab",
             seed: int = 7, *,
             on_visit: Callable[[str, int, Basket], None] | None = None) -> pd.DataFrame:
    if shoppers < 1 or days < 1 or mode not in ("aa", "ab"):
        raise ValueError("Use positive shoppers and days and mode aa or ab.")
    population_seed, visit_seed, basket_seed, weather_seed = np.random.SeedSequence(seed).spawn(4)
    visits_rng = np.random.default_rng(visit_seed)
    baskets_rng = np.random.default_rng(basket_seed)
    weather_rng = np.random.default_rng(weather_seed)
    try:
        cohort = [
            shopper for shopper in population(shoppers, np.random.default_rng(population_seed))
            if shopper.distance_km < c.CATCHMENT_KM
        ]
        rows = [[shopper.id, assigner.variant(shopper.id), 0, 0.0, 0.0, 0]
                for shopper in cohort]
        promotions = [row[1] if mode == "ab" else c.CONTROL for row in rows]
        for day in range(days):
            if c.CALIBRATION is None:
                weather = visits_rng.normal(0, c.WEATHER_SD)
            elif day % 7 == 0:
                # A common weekly shock preserves the weekday profile in short runs.
                weather = weather_rng.normal(0, c.WEEKLY_WEATHER_SD)
            noise = visits_rng.normal(0, c.VISIT_NOISE_SD, len(cohort))
            draws = visits_rng.random(len(cohort))
            for shopper, row, promo, shock, draw in zip(cohort, rows, promotions, noise, draws):
                if draw >= visit_probability(shopper, promo, day, weather, shock):
                    continue
                row[2] += 1
                assigner.track("store_visit", shopper.id)
                basket = choose_basket(shopper, promo, baskets_rng)
                if on_visit is not None:
                    on_visit(shopper.id, day, basket)
                if basket.items:
                    row[3] += basket.revenue
                    row[4] += basket.margin
                    row[5] += basket.items
                    assigner.track("purchase", shopper.id, basket.revenue)
                    assigner.track("gross_margin", shopper.id, basket.margin)
    finally:
        assigner.close()
    frame = pd.DataFrame(rows, columns=COLUMNS)
    return frame.round({"revenue": 2, "margin": 2})


def write_run(frame: pd.DataFrame, shoppers: int, days: int, mode: str,
              seed: int, backend: str, root: Path = Path("runs")) -> Path:
    path = root / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    path.mkdir(parents=True)
    frame.to_csv(path / "shoppers.csv", index=False)
    by_arm = frame.groupby("variant").size()
    summary = {
        "shoppers": shoppers, "exposed": len(frame), "days": days,
        "mode": mode, "seed": seed, "backend": backend,
        "arm_counts": {arm: int(by_arm.get(arm, 0)) for arm in (c.CONTROL, c.VARIANT)},
        "expected_directions": (
            c.EXPECTED_DIRECTIONS if mode == "ab"
            else dict.fromkeys(c.EXPECTED_DIRECTIONS, 0)
        ),
    }
    (path / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return path
