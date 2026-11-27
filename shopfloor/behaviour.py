"""Apply local decision-model tables to the simulator's promo response."""

import json
import os
from collections import defaultdict
from functools import lru_cache
from math import log, log1p
from pathlib import Path
from statistics import mean

import numpy as np

from . import config as c
from .population import PRICE_SENSITIVITY_MEDIAN, Shopper

DEFAULT_TABLE = Path(__file__).resolve().parents[1] / "data/behaviour/cloudflare__clef-flash.json"
_FITTED_SCALES = (c.CALIBRATION or {}).get("promo_response", {}).get("fitted_scales", {})
VISIT_SHIFT_SCALE = _FITTED_SCALES.get("visit_shift", 1.0)
MULTIBUY_UPTAKE_SCALE = _FITTED_SCALES.get("multibuy_uptake", 1.0)


def nearest(value: float, grid: tuple[int, ...]) -> int:
    return min(grid, key=lambda point: abs(value - point))


def segment(shopper: Shopper) -> tuple[str, str]:
    deal = shopper.deal_type
    if deal not in ("threshold", "multibuy"):
        deal = "neutral"
    sensitivity = "high" if shopper.price_sensitivity > PRICE_SENSITIVITY_MEDIAN else "low"
    return deal, sensitivity


def visit_archetype(shopper: Shopper) -> tuple[str, str, int, int]:
    return (*segment(shopper), nearest(shopper.household_size, (1, 2, 4)),
            nearest(shopper.distance_km, (1, 3, 6)))


def _logit(probability: float) -> float:
    p = min(max(probability, 1e-6), 1 - 1e-6)
    return log(p) - log1p(-p)


def baseline_padding_rate(gap: float, proneness: float) -> float:
    if 0 < gap < c.PADDING_WINDOW:
        return proneness * (1 - gap / c.PADDING_WINDOW)
    return 0.0


class BehaviourTable:
    def __init__(self, path: Path, *, validate: bool = False):
        data = json.loads(path.read_text())
        self.model = data["model"]
        if validate:
            if not isinstance(self.model, str) or not self.model.strip():
                raise ValueError("model must be a nonempty name")
            for section in ("visit", "padding", "bogo"):
                for row in data[section]:
                    p = row["p"]
                    if type(p) not in (int, float) or not 0 <= p <= 1:
                        raise ValueError(f"{section} probabilities must be in [0, 1]")
            for row in data["padding"]:
                if not np.isfinite(row["gap"]):
                    raise ValueError("padding gaps must be finite")
        visit_logits = {
            (r["deal"], r["sens"], r["hh"], r["dist"], r["promo"]): _logit(r["p"])
            for r in data["visit"]
        }
        self.visit_shifts = {
            key: value - visit_logits[(*key[:-1], "none")]
            for key, value in visit_logits.items()
        }
        padding = defaultdict(list)
        for row in data["padding"]:
            padding[row["deal"], row["sens"]].append((row["gap"], row["p"]))
        self.padding_curves = {
            key: tuple(zip(*sorted(points))) for key, points in padding.items()
        }
        self.padding_mean = mean(row["p"] for row in data["padding"])

        bogo = defaultdict(dict)
        for row in data["bogo"]:
            bogo[row["deal"], row["sens"], row["hh"]][row["category"]] = row["p"]
        self.bogo_rates = bogo
        self.bogo_means = {key: mean(rates.values()) for key, rates in bogo.items()}

    def promo_shift(self, shopper: Shopper, promo: str) -> float:
        if promo == "none":
            return 0.0
        return VISIT_SHIFT_SCALE * self.visit_shifts[(*visit_archetype(shopper), promo)]

    def padding_probability(self, shopper: Shopper, gap: float, proneness: float) -> float:
        baseline = baseline_padding_rate(gap, proneness)
        if not baseline or not self.padding_mean:
            return 0.0
        gaps, probabilities = self.padding_curves[segment(shopper)]
        ratio = np.interp(gap, gaps, probabilities) / self.padding_mean
        return min(max(float(baseline * ratio), 0.0), 1.0)

    def bogo_score(self, shopper: Shopper, category: str) -> float:
        key = (*segment(shopper), nearest(shopper.household_size, (1, 4)))
        return self.bogo_rates[key].get(category, self.bogo_means[key])

    def bogo_probability(self, shopper: Shopper, category: str) -> float:
        return min(max(self.bogo_score(shopper, category) * MULTIBUY_UPTAKE_SCALE, 0.0), 1.0)


@lru_cache
def _load_table(selection: str, cwd: Path | None = None) -> BehaviourTable:
    path = Path(selection)
    return BehaviourTable(path if cwd is None else cwd / path)


def load_behaviour() -> BehaviourTable | None:
    selection = os.environ.get("SHOPFLOOR_BEHAVIOUR", str(DEFAULT_TABLE))
    if selection == "none":
        return None
    return _load_table(selection, None if Path(selection).is_absolute() else Path.cwd())
