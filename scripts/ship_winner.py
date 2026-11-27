"""Complete a weekly promo experiment using its local and warehouse readouts."""

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

from flagsmith_admin import (
    FEATURE_ID, METRIC_IDS, VARIANT_ID, call, environment, environment_argument, feature_state,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shopfloor import config as c
from shopfloor.analysis import analyze


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    environment_argument(parser)
    parser.add_argument("--experiment", type=int, required=True)
    parser.add_argument("--run", type=Path, help="saved run directory (defaults to latest matching run)")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    base = environment(parser, args)
    path = f"{base}/experiments/{args.experiment}/"
    exp = call("GET", path)
    if exp["feature"]["id"] != FEATURE_ID or exp["status"] not in ("running", "paused", "completed"):
        parser.error("Expected a running, paused or completed weekly_promo experiment.")
    candidates = [Path(args.run)] if args.run else sorted(Path("runs").glob("*/"), reverse=True)
    rehearsal = candidates[0] / "report.json" if args.run else None
    if rehearsal is not None and rehearsal.is_file():
        report = json.loads(rehearsal.read_text())
        if (report.get("backend") != "flagsmith" or report.get("flag_key") != c.FEATURE
                or report.get("variant_key") != c.VARIANT
                or report.get("instrumentation", {}).get("experiment_id") != args.experiment):
            parser.error("The rehearsal report does not match the requested Flagsmith experiment.")
        local = {"decision": "Ship" if report.get("verdict") == "Run it live" else "Don't ship"}
        run = candidates[0]
    else:
        local = None
    for run in ([] if local else candidates):
        summary = run / "summary.json"
        if not summary.is_file():
            continue
        metadata = json.loads(summary.read_text())
        if (metadata.get("experiment_id") == args.experiment
                and metadata.get("backend") == "flagsmith" and metadata.get("mode") == "ab"
                and not metadata.get("kill_switch")):
            break
    else:
        if local is None:
            parser.error("No matching saved Flagsmith A/B run. Supply its directory with --run.")
    if local is None:
        local = analyze(pd.read_csv(run / "shoppers.csv"), metadata)
    snapshot = call("GET", f"{path}results/").get("results") or {}
    payload = snapshot.get("payload") or {}
    by_id = {row["metric_id"]: row for row in payload.get("metrics", [])}
    try:
        revenue, margin, visit = [by_id[metric]["inference"][c.VARIANT] for metric in METRIC_IDS]
        warehouse_pass = (
            revenue["lift"] >= c.REVENUE_MDE and revenue["ci_low"] > 0
            and margin["ci_low"] >= -c.MARGIN_TOLERANCE
            and (payload.get("srm_p_value") is None or payload["srm_p_value"] >= c.ALPHA)
        )
        print(f"Warehouse lifts: revenue {revenue['lift']:.2%}, margin {margin['lift']:.2%}, "
              f"store visit {visit['lift']:.2%}")
    except (KeyError, TypeError):
        parser.error("The warehouse has not returned a usable result for all three metrics.")
    ship = local["decision"] == "Ship" and warehouse_pass
    weight = 100 if ship else 0
    decision = {"rollout_decision": "variant", "rollout_variant": VARIANT_ID} if ship else {
        "rollout_decision": "control",
    }
    print(f"Local readout {run}: {local['decision']}. "
          f"Warehouse thresholds {'pass' if warehouse_pass else 'fail'}.")
    print(f"{'Apply' if args.apply else 'Dry run'}: complete experiment {args.experiment} "
          f"with {decision['rollout_decision']} and {c.VARIANT} at {weight}%.")
    if not args.apply:
        return
    if exp["status"] != "completed":
        exp = call("POST", f"{path}complete/", decision)
    if exp["status"] != "completed" or any(exp.get(key) != value for key, value in decision.items()):
        raise SystemExit("Experiment completion does not match the requested decision.")
    state = feature_state(base, FEATURE_ID)
    weights = {row["multivariate_feature_option"]: row["percentage_allocation"]
               for row in state["multivariate_feature_state_values"]}
    actual = weights.get(VARIANT_ID, 0)
    if not state["enabled"] or (not ship and state["feature_state_value"] != c.CONTROL):
        raise SystemExit("Flagsmith completed the experiment but the flag baseline is unexpected.")
    if actual != weight:
        raise SystemExit(f"Flagsmith completed the experiment but returned allocation {actual}%.")
    print(f"Verified completed and {c.VARIANT} at {actual:g}%.")


if __name__ == "__main__":
    main()
