"""YAML schema for a two-arm rehearsal."""

import math
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import yaml

from . import config as c
from .behaviour import BehaviourTable

OUTCOMES = {
    ("purchase", "sum"): "revenue",
    ("gross_margin", "sum"): "margin",
    ("store_visit", "count"): "visits",
    ("store_visit", "occurrence"): "visit_occurrence",
}
DEFAULT_AGGREGATION = {"purchase": "sum", "gross_margin": "sum", "store_visit": "occurrence"}


def fields(value, path, required, optional=()):
    if not isinstance(value, dict):
        raise ValueError(f"{path} must be a mapping.")
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        keys = ", ".join(map(str, sorted(missing or extra, key=str)))
        raise ValueError(f"{path} has {'missing' if missing else 'unknown'} fields: {keys}.")
    return value


def string(value, path):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path} must be a nonempty string.")
    return value


def number(value, path, low, high=math.inf, *, exclusive=False):
    if type(value) in (int, float):
        try:
            if math.isfinite(value) and ((low < value < high) if exclusive else (low <= value <= high)):
                return float(value)
        except OverflowError:
            pass
    bounds = f"({low}, {high})" if exclusive else f"[{low}, {high}]"
    raise ValueError(f"{path} must be a finite number in {bounds}.")


def validate_offer(offer, path):
    if not isinstance(offer, dict):
        raise ValueError(f"{path} must be an offer mapping.")
    kinds = offer.keys() & {"threshold", "multibuy_discount", "percent_off"}
    if len(kinds) != 1:
        raise ValueError(f"{path} must specify exactly one of threshold, multibuy_discount, percent_off.")
    kind, = kinds
    if kind == "threshold":
        fields(offer, path, ("label", "threshold", "discount"))
        threshold = number(offer["threshold"], f"{path}.threshold", 0, exclusive=True)
        number(offer["discount"], f"{path}.discount", 0, threshold)
    else:
        required = ("label", kind, "eligible") if kind == "multibuy_discount" else ("label", kind)
        fields(offer, path, required, ("eligible",))
        number(offer[kind], f"{path}.{kind}", 0, 1)
        if "eligible" in offer:
            categories = {category[0] for category in c.CATEGORIES}
            eligible = offer["eligible"]
            if (not isinstance(eligible, list) or not eligible or
                    any(not isinstance(item, str) or item not in categories for item in eligible)):
                raise ValueError(f"{path}.eligible must list known store categories.")
    string(offer["label"], f"{path}.label")


@dataclass(frozen=True)
class Metric:
    event: str
    aggregation: str
    direction: str
    tolerance: float = 0

    @property
    def column(self):
        return OUTCOMES[self.event, self.aggregation]


def parse_metric(value, path, *, guardrail=False):
    required = ("event", "direction", "tolerance") if guardrail else ("event", "direction")
    fields(value, path, required, ("aggregation",))
    event = string(value["event"], f"{path}.event")
    aggregation = string(value.get("aggregation", DEFAULT_AGGREGATION.get(event, "")),
                         f"{path}.aggregation") if event in DEFAULT_AGGREGATION else ""
    if (event, aggregation) not in OUTCOMES:
        supported = ", ".join(f"{name}/{agg}" for name, agg in OUTCOMES)
        raise ValueError(f"{path} must specify a simulated event/aggregation pair: {supported}.")
    if value["direction"] not in ("increase", "decrease"):
        raise ValueError(f"{path}.direction must be increase or decrease.")
    return Metric(event, aggregation, value["direction"],
                  number(value.get("tolerance", 0), f"{path}.tolerance", 0))


@dataclass(frozen=True)
class RehearsalConfig:
    flag_key: str
    control_key: str
    variant_key: str
    offers: dict
    primary: Metric
    guardrails: tuple[Metric, ...]
    secondary: tuple[Metric, ...]
    mde: float
    alpha: float
    power: float
    behaviour: BehaviourTable | None

    @property
    def arms(self):
        return self.control_key, self.variant_key


def load_config(path: Path) -> RehearsalConfig:
    try:
        raw = yaml.safe_load(path.read_text())
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        raise ValueError(f"Could not read rehearsal config {path}: {error}") from error
    return parse_config(raw, path.parent)


def parse_config(raw: dict, base: Path) -> RehearsalConfig:
    fields(raw, "config", ("flag_key", "control_key", "variant_key", "offers", "primary",
                           "guardrails", "mde", "alpha", "power", "behaviour_model"), ("secondary",))
    flag, control, variant = (string(raw[key], key) for key in ("flag_key", "control_key", "variant_key"))
    if control == variant or "none" in (control, variant):
        raise ValueError("control_key and variant_key must be distinct and cannot use the reserved key 'none'.")
    offers = fields(raw["offers"], "offers", (control, variant))
    for arm, offer in offers.items():
        validate_offer(offer, f"offers.{arm}")
    primary = parse_metric(raw["primary"], "primary")
    if not isinstance(raw["guardrails"], list) or not raw["guardrails"]:
        raise ValueError("guardrails must be a nonempty list.")
    guardrails = tuple(parse_metric(value, f"guardrails[{i}]", guardrail=True)
                       for i, value in enumerate(raw["guardrails"]))
    secondary_rows = raw.get("secondary", [])
    if not isinstance(secondary_rows, list):
        raise ValueError("secondary must be a list.")
    secondary = tuple(parse_metric(value, f"secondary[{i}]") for i, value in enumerate(secondary_rows))
    metrics = (primary, *guardrails, *secondary)
    if len({metric.column for metric in metrics}) != len(metrics):
        raise ValueError("Metrics must use distinct event/aggregation pairs.")
    mde = number(raw["mde"], "mde", 0, exclusive=True)
    alpha = number(raw["alpha"], "alpha", 0, 1, exclusive=True)
    power = number(raw["power"], "power", 0.5, 1, exclusive=True)
    model_path = base / string(raw["behaviour_model"], "behaviour_model")
    try:
        behaviour = BehaviourTable(model_path, validate=True)
        for deal, sens in product(("neutral", "threshold", "multibuy"), ("low", "high")):
            behaviour.padding_curves[deal, sens]
            for hh in (1, 4):
                behaviour.bogo_means[deal, sens, hh]
            for hh, distance, promo in product((1, 2, 4), (1, 3, 6), (c.CONTROL, c.VARIANT)):
                if not math.isfinite(behaviour.visit_shifts[deal, sens, hh, distance, promo]):
                    raise ValueError("nonfinite visit shift")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError(f"Invalid behaviour_model {model_path}: {error}") from error
    return RehearsalConfig(flag, control, variant, offers, primary, guardrails, secondary, mde, alpha, power, behaviour)
