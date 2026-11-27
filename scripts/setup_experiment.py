"""Plan or apply the calibrated weekly promo experiment setup."""

import argparse

from flagsmith_admin import (
    FEATURE_ID, METRIC_IDS, OUTDATED, VARIANT_ID, call, environment,
    environment_argument, listing,
)

EXPERIMENT_NAME = "Weekly promo v2 (calibrated shoppers)"
SUPERSEDED_NOTE = "superseded: simulator recalibrated"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    environment_argument(parser)
    parser.add_argument("--feature-id", type=int, default=FEATURE_ID)
    parser.add_argument("--variant-id", type=int, default=VARIANT_ID)
    parser.add_argument("--supersede", type=int, choices=[OUTDATED])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--start", action="store_true")
    args = parser.parse_args()
    base = environment(parser, args)
    path = f"{base}/experiments/"
    previous = call("GET", f"{path}{OUTDATED}/")
    if previous["feature"]["id"] != args.feature_id:
        parser.error("The original experiment uses a different feature.")
    metrics = [{"metric": row["metric"], "expected_direction": row["expected_direction"]}
               for row in previous["metrics"]]
    if {row["metric"] for row in metrics} != set(METRIC_IDS):
        parser.error("The original experiment's metric IDs have changed.")
    existing = next((exp for exp in listing(path) if exp["name"] == EXPERIMENT_NAME), None)
    if existing and existing["feature"]["id"] != args.feature_id:
        parser.error("The matching experiment uses a different feature.")
    hypothesis = previous["hypothesis"].split(f"\n\n{SUPERSEDED_NOTE}", 1)[0]
    rollout = {
        "enabled": True, "rollout_percentage": 100,
        "feature_state_value": {"type": "string", "value": "spend50_save10"},
        "multivariate_feature_state_values": [
            {"multivariate_feature_option": args.variant_id, "percentage_allocation": 50}],
    }

    print("Apply" if args.apply else "Dry run")
    if args.supersede:
        print(f"Experiment {OUTDATED} ({previous['status']}): record '{SUPERSEDED_NOTE}' "
              "in the hypothesis and complete with control.")
    else:
        print(f"Experiment {OUTDATED} ({previous['status']}): leave as is.")
    if existing:
        print(f"Reuse experiment {existing['id']} ({existing['status']}).")
    else:
        print(f"Create {EXPERIMENT_NAME!r} with metrics {', '.join(map(str, METRIC_IDS))}, "
              "50/50 allocation, 100% rollout and the original hypothesis.")
    print("Start the new experiment if created." if args.start else "Do not start the new experiment.")
    if not args.apply:
        return
    if args.start and previous["status"] in ("running", "paused") and not args.supersede:
        parser.error(f"Starting requires completing experiment {OUTDATED} first.")
    if args.supersede:
        old_path = f"{path}{OUTDATED}/"
        if SUPERSEDED_NOTE not in previous["hypothesis"]:
            call("PATCH", old_path, {"hypothesis": f"{hypothesis}\n\n{SUPERSEDED_NOTE}"})
        if previous["status"] != "completed":
            previous = call("POST", f"{old_path}complete/", {"rollout_decision": "control"})
            if previous["status"] != "completed":
                raise SystemExit(f"Experiment {OUTDATED} did not complete.")
    exp = existing or call("POST", path, {
        "feature": args.feature_id, "name": EXPERIMENT_NAME, "hypothesis": hypothesis,
        "metrics": metrics, "experiment_rollout": rollout,
    })
    if args.start and exp["status"] == "created":
        exp = call("POST", f"{path}{exp['id']}/start/")
    print(f"Experiment {exp['id']} status={exp['status']}")


if __name__ == "__main__":
    main()
