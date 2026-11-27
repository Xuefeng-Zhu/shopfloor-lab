"""Export sampled shopper paths and full-cohort metrics for the visual replay."""

import argparse
import json
from pathlib import Path

import numpy as np

from . import config as c
from .analysis import analyze
from .assign import FlagsmithAssigner, LocalAssigner
from .choice import Basket
from .population import population, shopper_traits
from .simulate import simulate

NO_VISIT = dict(visited=False, items=0, padded_to_threshold=False,
                took_second_unit=False, revenue=0, margin=0)


def export_replay(out: Path, *, sample: int = 240, seed: int = 7,
                  shoppers: int = c.RUN_SHOPPERS, days: int = c.RUN_DAYS,
                  backend: str = "local") -> None:
    if sample < 1 or seed < 0 or shoppers < 1 or days < 1:
        raise ValueError("Use positive sample, shoppers and days, and a nonnegative seed.")
    if backend not in ("local", "flagsmith"):
        raise ValueError("Use the local or flagsmith backend.")

    # Match the simulator's population stream. Replay sampling uses a separate stream.
    population_seed, _, _, replay_seed = np.random.SeedSequence(seed).spawn(4)
    rng = np.random.default_rng(replay_seed)
    cohort = [shopper for shopper in population(shoppers, np.random.default_rng(population_seed))
              if shopper.distance_km < c.CATCHMENT_KM]
    assigner = LocalAssigner() if backend == "local" else FlagsmithAssigner()
    assignments = {}
    try:
        assigner.prepare()
        promos = ({"none": "No promotion"} if assigner.kill_switch else
                  {arm: assigner.promo_config[arm]["label"] for arm in (c.CONTROL, c.VARIANT)})
        groups = {arm: [] for arm in promos}
        for shopper in cohort:
            arm = assigner.variant(shopper.id, shopper_traits(shopper))
            assignments[shopper.id] = arm
            groups[arm].append(shopper)
    except Exception:
        assigner.close()
        raise

    sampled = {}
    totals = {}
    for arm, group in groups.items():
        totals[arm] = [[0, 0, 0] for _ in range(days)]
        for index in rng.choice(len(group), min(sample, len(group)), replace=False):
            shopper = group[index]
            angle = rng.uniform(0, np.pi * 2)
            radius = shopper.distance_km / c.CATCHMENT_KM
            sampled[shopper.id] = {
                "id": shopper.id, "variant": arm, "distance_km": round(shopper.distance_km, 3),
                "home": {"x": round(float(radius * np.cos(angle)), 4),
                         "y": round(float(radius * np.sin(angle)), 4)},
                "household_size": shopper.household_size, "deal_type": shopper.deal_type,
                "events": [NO_VISIT] * days,
            }

    def on_visit(shopper_id: str, day: int, basket: Basket) -> None:
        total = totals[assignments[shopper_id]][day]
        total[0] += 1
        total[1] += round(basket.revenue * 100)
        total[2] += round(basket.margin * 100)
        if shopper_id in sampled:
            sampled[shopper_id]["events"][day] = dict(
                visited=True, items=basket.items, padded_to_threshold=basket.padded_to_threshold,
                took_second_unit=basket.took_second_unit, revenue=basket.revenue,
                margin=basket.margin,
            )

    frame = simulate(shoppers, days, assigner, seed=seed, on_visit=on_visit)
    arms = {}
    for arm, group in groups.items():
        visits = revenue = margin = 0
        daily = []
        for day, (day_visits, day_revenue, day_margin) in enumerate(totals[arm], 1):
            visits += day_visits
            revenue += day_revenue
            margin += day_margin
            daily.append(dict(
                day=day, shoppers=len(group), exposed=0 if assigner.kill_switch else len(group), visits=day_visits,
                revenue=day_revenue / 100, margin=day_margin / 100,
                cumulative=dict(exposed=0 if assigner.kill_switch else len(group), visits=visits,
                                revenue=revenue / 100, margin=margin / 100),
            ))
        arms[arm] = dict(promo=promos[arm], daily=daily,
                         shoppers=[shopper for shopper in sampled.values()
                                   if shopper["variant"] == arm])

    payload = dict(
        feature=c.FEATURE, days=days, seed=seed, backend=backend, arms=arms,
        kill_switch=assigner.kill_switch,
        analysis=analyze(frame, dict(mode="ab", days=days, kill_switch=assigner.kill_switch,
                                     expected_directions=c.EXPECTED_DIRECTIONS)),
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("web/replay.json"))
    parser.add_argument("--sample", type=int, default=240, help="Maximum shoppers drawn per arm")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--shoppers", type=int, default=c.RUN_SHOPPERS)
    parser.add_argument("--days", type=int, default=c.RUN_DAYS)
    parser.add_argument("--backend", choices=("local", "flagsmith"), default="local")
    try:
        export_replay(**vars(parser.parse_args()))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
