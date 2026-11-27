"""Shopper-level readout, including zero outcomes for exposed nonvisitors."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from . import config as c


def sample_ratio(counts: tuple[int, int]) -> float:
    if sum(counts) == 0:
        raise ValueError("Sample-ratio check needs an exposed cohort.")
    return float(stats.chisquare(counts, np.asarray(c.ALLOCATION) * sum(counts)).pvalue)


def bootstrap_difference(control: np.ndarray, variant: np.ndarray,
                         seed: int = 7, draws: int = 2000) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    differences = np.empty(draws)
    for start in range(0, draws, 64):
        batch = differences[start:start + 64]
        treatment_means = rng.choice(variant, (len(batch), len(variant))).mean(axis=1)
        control_means = rng.choice(control, (len(batch), len(control))).mean(axis=1)
        batch[:] = treatment_means - control_means
    return tuple(np.quantile(differences, (c.ALPHA / 2, 1 - c.ALPHA / 2)))


def segment_lifts(frame: pd.DataFrame) -> dict:
    masks = {}
    if "deal_type" in frame:
        masks["multibuy_lovers"] = frame["deal_type"].eq("multibuy")
    if "household_size" in frame:
        masks["large_households"] = frame["household_size"].ge(4)
    segments = {}
    for name, mask in masks.items():
        groups = [frame.loc[mask & frame["variant"].eq(arm)]
                  for arm in (c.CONTROL, c.VARIANT)]
        counts = list(map(len, groups))
        metrics = {}
        for metric in ("revenue", "margin", "visit_rate", "visit_occurrence"):
            control, variant = (group[metric].to_numpy(dtype=float) for group in groups)
            if min(counts) < 2 or control.mean() == 0:
                metrics[metric] = None
                continue
            baseline = control.mean()
            # Resampling ratios becomes undefined when a bootstrap control mean is zero.
            # Scale the absolute difference interval by the observed control mean.
            low, high = bootstrap_difference(control, variant)
            metrics[metric] = {
                "lift": float(variant.mean() / baseline - 1),
                "ci": sorted((float(low / baseline), float(high / baseline))),
            }
        segments[name] = {"counts": counts, "metrics": metrics}
    return segments


def readout(path: Path) -> str:
    metadata = json.loads((path / "summary.json").read_text())
    return analyze(pd.read_csv(path / "shoppers.csv"), metadata)["text"]


def analyze(frame: pd.DataFrame, metadata: dict) -> dict:
    """Return the shared experiment readout as structured metrics and CLI text."""
    if metadata.get("kill_switch"):
        return {"decision": None, "segments": {},
                "text": "Promo kill switch on. No promotions or experiment exposures."}
    frame = frame.copy()
    frame["visit_occurrence"] = frame["visits"] > 0
    frame["visit_rate"] = frame["visits"] / metadata["days"]
    groups = [frame[frame["variant"] == arm] for arm in (c.CONTROL, c.VARIANT)]
    counts = tuple(map(len, groups))
    if min(counts) < 2:
        raise ValueError("Analysis needs at least two exposed shoppers in each arm.")
    srm = sample_ratio(counts)
    lines = [
        f'{metadata["mode"].upper()} | {metadata["days"]} days | {sum(counts):,} exposed',
        f"{c.CONTROL} n={counts[0]:,} | {c.VARIANT} n={counts[1]:,}",
        f"Sample ratio chi-square p={srm:.4g} ({'FAIL' if srm < c.ALPHA else 'pass'})",
        f"{'Metric':<18} {'Control':>10} {'Variant':>10} {'Lift':>10}   Model comparison",
    ]
    relative = {}
    for metric in ("revenue", "margin", "visit_rate", "visit_occurrence"):
        baseline, treatment = (group[metric].mean() for group in groups)
        difference = treatment - baseline
        lift = difference / baseline if baseline else np.nan
        relative[metric] = lift
        directions = metadata["expected_directions"]
        direction = directions.get(metric, directions["visit_rate"])
        expected = {1: "higher", -1: "lower", 0: "equal"}[direction]
        comparison = (("matches" if np.sign(difference) == direction else "differs")
                      if direction else "sampling variation expected")
        lines.append(f"{metric:<18} {baseline:10.4f} {treatment:10.4f} "
                     f"{lift:10.2%}   {expected} ({comparison})")

    control, variant = (group["revenue"].to_numpy() for group in groups)
    if np.all(control == control[0]) and np.all(variant == variant[0]):
        pvalue = 1.0 if control[0] == variant[0] else 0.0
    else:
        pvalue = stats.ttest_ind(variant, control, equal_var=False).pvalue
    low, high = bootstrap_difference(control, variant)
    lines.append(f"Revenue Welch p={pvalue:.4g} | 95% bootstrap CI (variant − control) "
                 f"[${low:.2f}, ${high:.2f}] per exposed shopper")

    control, variant = (group["margin"].to_numpy() for group in groups)
    scaled_control = control * (1 - c.MARGIN_TOLERANCE)
    contrast = variant.mean() - scaled_control.mean()
    variance_terms = np.array([variant.var(ddof=1) / len(variant),
                               scaled_control.var(ddof=1) / len(control)])
    variance = variance_terms.sum()
    lower = contrast
    if variance:
        df = variance**2 / ((variance_terms**2 / (np.array(counts[::-1]) - 1)).sum())
        lower -= stats.t.ppf(1 - c.ALPHA, df) * np.sqrt(variance)
    margin_pass = control.mean() > 0 and lower >= 0
    lines.append(f"Margin guardrail ({c.MARGIN_TOLERANCE:.0%} tolerance) "
                 f"{'pass' if margin_pass else 'fail'} | one-sided 95% lower bound "
                 f"vs. tolerance ${lower:.2f} per exposed shopper")
    segments = segment_lifts(frame)
    for name, segment in segments.items():
        control_count, variant_count = segment["counts"]
        lines.append(f"{name} | control n={control_count:,} | variant n={variant_count:,}")
        for metric, result in segment["metrics"].items():
            if result is None:
                lines.append(f"  {metric} | lift unavailable")
            else:
                segment_low, segment_high = result["ci"]
                lines.append(f"  {metric} | {result['lift']:+.2%} lift | "
                             f"95% bootstrap CI [{segment_low:+.2%}, {segment_high:+.2%}]")
    success = None
    if metadata["mode"] == "ab":
        success = (srm >= c.ALPHA and relative["revenue"] >= c.REVENUE_MDE
                   and pvalue < c.ALPHA and margin_pass)
        lines.append(f"Decision {'meets preregistered thresholds' if success else 'does not meet preregistered thresholds'}")
    return {
        "segments": segments,
        "lifts": {metric: float(lift) if np.isfinite(lift) else None
                  for metric, lift in relative.items()},
        "revenue_ci": [float(low), float(high)],
        "revenue_p": float(pvalue),
        "srm_p": srm,
        "srm_pass": srm >= c.ALPHA,
        "margin_guardrail": {
            "passed": bool(margin_pass),
            "tolerance": c.MARGIN_TOLERANCE,
            "lower_bound": float(lower),
        },
        "decision": None if success is None else ("Ship" if success else "Don't ship"),
        "text": "\n".join(lines),
    }
