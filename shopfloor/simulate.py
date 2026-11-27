"""Enroll a catchment cohort and record shopper-level outcomes."""

import hashlib
import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as c
from .assign import Assigner
from .behaviour import BehaviourTable
from .choice import Basket, choose_basket, visit_probability
from .population import population, shopper_traits

COLUMNS = ["shopper_id", "variant", "visits", "revenue", "margin", "items",
           "household_size", "deal_type", "price_band", "distance_band"]


def simulate(shoppers: int, days: int, assigner: Assigner, mode: str = "ab",
             seed: int = 7, *,
             behaviour: BehaviourTable | None = None,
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
        assigner.prepare()
        traits = [shopper_traits(shopper) for shopper in cohort]
        rows = [[shopper.id, assigner.variant(shopper.id, identity), 0, 0.0, 0.0, 0,
                 *(identity[name] for name in COLUMNS[6:])] for shopper, identity in zip(cohort, traits)]
        promotions = [row[1] if mode == "ab" or assigner.kill_switch else c.CONTROL
                      for row in rows]
        visit_promos = []
        for promo in promotions:
            offer = assigner.promo_config.get(promo, {})
            if "threshold" in offer:
                visit_promos.append(c.CONTROL)
            elif "multibuy_discount" in offer:
                visit_promos.append(c.VARIANT)
            else:
                visit_promos.append("none")
        for day in range(days):
            assigner.check_kill_switch()
            if c.CALIBRATION is None:
                weather = visits_rng.normal(0, c.WEATHER_SD)
            elif day % 7 == 0:
                # A common weekly shock preserves the weekday profile in short runs.
                weather = weather_rng.normal(0, c.WEEKLY_WEATHER_SD)
            noise = visits_rng.normal(0, c.VISIT_NOISE_SD, len(cohort))
            draws = visits_rng.random(len(cohort))
            for shopper, row, promo, visit_promo, shock, draw in zip(
                cohort, rows, promotions, visit_promos, noise, draws
            ):
                if draw >= visit_probability(shopper, visit_promo, day, weather, shock,
                                             behaviour=behaviour):
                    continue
                row[2] += 1
                assigner.track("store_visit", shopper.id)
                basket = choose_basket(shopper, promo, baskets_rng, assigner.promo_config,
                                       behaviour=behaviour)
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
    frame.attrs.update(promo_config=assigner.promo_config, kill_switch=assigner.kill_switch,
                       experiment_id=assigner.experiment_id)
    return frame.round({"revenue": 2, "margin": 2})


def write_run(frame: pd.DataFrame, shoppers: int, days: int, mode: str,
              seed: int, backend: str, root: Path = Path("runs")) -> Path:
    path = root / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    path.mkdir(parents=True)
    frame.to_csv(path / "shoppers.csv", index=False)
    by_arm = frame.groupby("variant").size()
    promo_config = frame.attrs.get("promo_config", c.PROMO_CONFIG)
    config_bytes = json.dumps(promo_config, sort_keys=True, separators=(",", ":")).encode()
    kill_switch = frame.attrs.get("kill_switch", False)
    summary = {
        "shoppers": shoppers, "exposed": 0 if kill_switch else len(frame), "days": days,
        "promo_config": promo_config, "promo_config_hash": hashlib.sha256(config_bytes).hexdigest(),
        "kill_switch": kill_switch, "experiment_id": frame.attrs.get("experiment_id"),
        "mode": mode, "seed": seed, "backend": backend,
        "arm_counts": {arm: int(by_arm.get(arm, 0)) for arm in (c.CONTROL, c.VARIANT)},
        "expected_directions": (
            c.EXPECTED_DIRECTIONS if mode == "ab"
            else dict.fromkeys(c.EXPECTED_DIRECTIONS, 0)
        ),
    }
    (path / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return path
