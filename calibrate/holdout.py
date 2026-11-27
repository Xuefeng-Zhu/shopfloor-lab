"""Fit on the early Complete Journey panel and evaluate the later days."""

import json
import os
import sys
from functools import partial
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from calibrate.dunnhumby import (
    distribution, fit_baseline, household_deal_shares, load_transactions,
    prepare_period, summarize_period,
)
from shopfloor import choice, config as c
from shopfloor import simulate as engine
from shopfloor.assign import LocalAssigner
from shopfloor.population import population

TRAIN = (1, 355)
TEST = (356, 711)
SEEDS = (7, 11, 23)
SHOPPERS = 30_000
DAYS = 14


class ControlAssigner(LocalAssigner):
    def variant(self, shopper_id):
        return c.CONTROL


def simulate_control(fit):
    names = choice.CATEGORY_NAMES.tolist()
    cohort_args = {
        "deal_beta": fit["deal_proneness_beta"],
        "size_probabilities": fit["household_size_probabilities"],
        "habit_mean": fit["visit_habit_mean"],
        "habit_sd": fit["visit_habit_sd"],
        "basket_scale_log_sd": fit["basket_scale_log_sd"],
        "affinity_log_sd": fit["category_affinity_log_sd"],
        "affinities": [fit["categories"][name]["affinity"] for name in names],
    }
    visits = []
    exposed = {}

    def record(shopper_id, day, basket):
        net_share = basket.revenue / basket.gross if basket.gross else 0.0
        category_net = np.asarray(basket.category_gross) * net_share
        deal_spend = basket.revenue if basket.discount else 0.0
        visits.append((seed, shopper_id, day % 7, basket.items, basket.revenue,
                       deal_spend, *category_net))

    # Swap the calibrated inputs for this run and use the baseline control behavior
    # assumed by fit_visits. The simulator retains its usual random streams.
    with (
        patch.multiple(c, CALIBRATION=fit, DAY_EFFECTS=fit["day_effects"],
                       BASE_ITEMS=fit["base_items"], ITEMS_PER_PERSON=fit["items_per_person"],
                       BASKET_OVERDISPERSION=fit["basket_overdispersion"]),
        patch.object(choice, "PRICE_QUANTILES", np.array(fit["unit_price_quantiles"]), create=True),
        patch.object(choice, "CATEGORY_UNIT_PRICES", tuple(
            np.array(fit["categories"][name]["unit_prices"]) for name in names
        ), create=True),
        patch.object(choice, "load_behaviour", return_value=None),
        patch.object(engine, "population", partial(population, **cohort_args)),
    ):
        for seed in SEEDS:
            result = engine.simulate(SHOPPERS, DAYS, ControlAssigner(), mode="aa",
                                     seed=seed, on_visit=record)
            exposed[str(seed)] = len(result)

    trips = pd.DataFrame(visits, columns=[
        "seed", "shopper_id", "weekday", "items", "SALES_VALUE", "deal_spend", *names,
    ])
    category_spend = trips[names].sum()
    spend = trips.groupby(["seed", "shopper_id"])[["SALES_VALUE", "deal_spend"]].sum()
    day_counts = trips.weekday.value_counts().reindex(range(7), fill_value=0)
    return {
        "trips_per_week": 7 * len(trips) / (DAYS * sum(exposed.values())),
        "items_per_trip": float(trips["items"].mean()),
        "spend_per_trip": distribution(trips.SALES_VALUE),
        "category_spend_shares": (category_spend / category_spend.sum()).to_dict(),
        "day_of_week_trip_shares": (day_counts / day_counts.sum()).to_list(),
        "deal_share_mean": float(household_deal_shares(spend).mean()),
    }, exposed


def metric_rows(metrics):
    yield "Trips per household per week", metrics["trips_per_week"]
    yield "Items per trip", metrics["items_per_trip"]
    for stat in ("mean", "median", "p10", "p90"):
        yield f"Spend per trip ({stat})", metrics["spend_per_trip"][stat]
    for name, *_ in c.CATEGORIES:
        yield f"Category share ({name})", metrics["category_spend_shares"][name]
    for day, value in enumerate(metrics["day_of_week_trip_shares"]):
        yield f"Trip share (DAY % 7 = {day})", value
    yield "Deal-share mean", metrics["deal_share_mean"]


def relative_errors(observed, test):
    return {
        label: value / target - 1 if target else None
        for (label, value), (_, target) in zip(metric_rows(observed), metric_rows(test), strict=True)
    }


def table(report):
    lines = [
        "| Metric | Train data | Test data | Simulated | Sim vs. test | Train vs. test (drift floor) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for (label, train), (_, test), (_, sim) in zip(
        *(metric_rows(report[key]) for key in ("train_data", "test_data", "simulated")), strict=True
    ):
        if "share" in label.lower():
            fmt = ".2%"
        else:
            fmt = ".3f" if label.startswith("Trips") else ".2f"
        values = [format(value, fmt) for value in (train, test, sim)]
        if label.startswith("Spend"):
            values = ["$" + value for value in values]
        for key in ("sim_vs_test", "train_vs_test"):
            error = report["relative_error"][key][label]
            values.append(format(error, "+.1%") if error is not None else "—")
        lines.append("| " + " | ".join([label, *values]) + " |")
    return "\n".join(lines)


def run(directory):
    raw = load_transactions(directory)
    train = prepare_period(directory, raw, TRAIN)
    fit = fit_baseline(directory, *train)
    train_data, _, train_prob, *_ = summarize_period(*train)
    del train
    test = prepare_period(directory, raw, TEST)
    del raw
    test_data, _, test_prob, *_ = summarize_period(*test)
    del test
    panel = train_prob.index.union(test_prob.index)
    stability = train_prob.reindex(panel, fill_value=0).corr(
        test_prob.reindex(panel, fill_value=0)
    )
    simulated, exposed = simulate_control(fit)
    return {
        "day_ranges": {"train": TRAIN, "test": TEST},
        "simulation": {"promo": c.CONTROL, "shoppers_per_seed": SHOPPERS,
                       "days": DAYS, "seeds": SEEDS, "exposed_by_seed": exposed},
        "train_data": train_data,
        "test_data": test_data,
        "simulated": simulated,
        "relative_error": {
            "sim_vs_test": relative_errors(simulated, test_data),
            "train_vs_test": relative_errors(train_data, test_data),
        },
        "visit_probability_stability": {"pearson_r": stability, "households": len(panel)},
    }


if __name__ == "__main__":
    source = Path(os.environ.get("DUNNHUMBY_DIR", "/workspace/work/dunnhumby"))
    report = run(source)
    (ROOT / "data" / "holdout.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(table(report))
