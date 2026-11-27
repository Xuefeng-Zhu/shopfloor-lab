#!/usr/bin/env python3
"""Evaluate one 50/50 Flagsmith snapshot against preregistered thresholds."""
import argparse
import json
import math
import sys


def evaluate(snapshot, args):
    result = snapshot["results"]
    if not result or not result["payload"] or not result["as_of"]:
        return {"verdict": "hold", "reason": "results pending"}
    if result["last_error_at"] and result["last_error_at"] >= result["as_of"]:
        return {"verdict": "hold", "reason": "warehouse refresh failed"}
    payload = result["payload"]
    arms = (args.control, args.variant)
    counts = {arm: 0 for arm in arms}
    for point in payload["exposures_timeseries"]["points"]:
        for arm, count in point["new_identities"].items():
            if arm not in counts or type(count) is not int or count < 0:
                raise ValueError("invalid exposure counts")
            counts[arm] += count
    n_control, n_variant = counts.values()
    total = n_control + n_variant
    report = {"verdict": "hold", "exposures": counts}
    if not min(n_control, n_variant) or total < args.min_exposures:
        return {**report, "reason": "insufficient exposure"}
    p = math.erfc(abs(n_control - n_variant) / math.sqrt(2 * total))
    report["srm_p"] = round(p, 6)
    if p < args.srm_alpha:
        return {**report, "reason": "sample ratio mismatch"}
    metrics = {row["metric_id"]: row for row in payload["metrics"]}
    checks = [(args.primary, args.direction, args.mde), *args.guardrail]
    report["metrics"] = {}
    for metric_id, direction, threshold in checks:
        metric = metrics[metric_id]
        for arm in arms:
            if metric["variants"][arm]["n"] != counts[arm]:
                return {**report, "reason": f"metric {metric_id} cohort incomplete"}
        inf = metric["inference"][args.variant]
        lift, low, high = (inf[field] for field in ("lift", "ci_low", "ci_high"))
        if not all(math.isfinite(v) for v in (lift, low, high)) or low > high:
            raise ValueError("invalid interval")
        bound = low if direction == "increase" else -high
        report["metrics"][metric_id] = {"lift": lift, "directional_bound": bound,
                                        "pass": bound >= threshold}
    if all(metric["pass"] for metric in report["metrics"].values()):
        report["verdict"] = "ship_variant"
    else:
        report["reason"] = "preregistered threshold missed"
    return report


def guardrail(value):
    try:
        metric_id, direction, tolerance = value.split(":")
        tolerance = float(tolerance)
        if direction in ("increase", "decrease") and math.isfinite(tolerance) and tolerance >= 0:
            return int(metric_id), direction, -tolerance
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("use METRIC_ID:increase|decrease:TOLERANCE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control", default="control")
    parser.add_argument("--variant", required=True)
    parser.add_argument("--primary", type=int, required=True)
    parser.add_argument("--direction", choices=["increase", "decrease"], default="increase")
    parser.add_argument("--mde", type=float, required=True)
    parser.add_argument("--guardrail", type=guardrail, action="append", default=[])
    parser.add_argument("--min-exposures", type=int, required=True)
    parser.add_argument("--srm-alpha", type=float, default=.01)
    args = parser.parse_args()
    ids = [args.primary, *(row[0] for row in args.guardrail)]
    if (args.control == args.variant or args.min_exposures < 2
            or not math.isfinite(args.mde) or args.mde < 0 or not 0 < args.srm_alpha < 1
            or len(set(ids)) != len(ids) or min(ids) < 1):
        parser.error("invalid arms, duplicate metric IDs or invalid thresholds")
    try:
        verdict = evaluate(json.load(sys.stdin), args)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        verdict = {"verdict": "hold", "reason": "missing or invalid result fields"}
    print(json.dumps(verdict, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
