"""Run the Development A/A pipeline check. Use --apply to write to Flagsmith."""

import argparse
import json
import time
from dataclasses import replace

from flagsmith.exceptions import FlagsmithFeatureDoesNotExistError

from shopfloor.agent.admin import Admin, METRIC_AGGREGATIONS, target
from shopfloor.agent.tools import ROOT
from shopfloor.assign import FlagsmithAssigner
from shopfloor.rehearsal_config import load_config
from shopfloor.rehearse import rehearse

NAME = "A/A pipeline check"
FLAG = "aa_check"


def setup(admin):
    metric_ids = [admin.metric_id(event, aggregation) for event, aggregation in METRIC_AGGREGATIONS.items()]
    feature = next((row for row in admin.listing(admin.features + "?search=aa_check")
                    if row["name"] == FLAG), None)
    if feature is None:
        feature = admin.call("POST", admin.features, {
            "name": FLAG, "type": "MULTIVARIATE", "default_enabled": False, "initial_value": "a",
            "multivariate_options": [{"type": "unicode", "string_value": "b", "key": "b",
                                      "default_percentage_allocation": 0}],
        })
    options = feature.get("multivariate_options") or list(
        admin.listing(f"{admin.features}{feature['id']}/mv-options/"))
    # The nested create endpoint can omit the variant key.
    if (feature["type"] == "MULTIVARIATE" and feature["initial_value"] == "a"
            and [(row["key"], row["string_value"]) for row in options] == [(None, "b")]):
        option = options[0]
        options = [admin.call("PUT", f"{admin.features}{feature['id']}/mv-options/{option['id']}/", {
            "key": "b", "type": "unicode", "string_value": "b",
            "default_percentage_allocation": 0, "feature": feature["id"],
        })]
    if (feature["type"] != "MULTIVARIATE" or feature["initial_value"] != "a"
            or [(row["key"], row["string_value"]) for row in options] != [("b", "b")]):
        raise ValueError("Existing aa_check feature has unexpected options.")
    existing = next((row for row in admin.listing(admin.experiments) if row["name"] == NAME), None)
    if existing:
        experiment = admin.call("GET", f"{admin.experiments}{existing['id']}/")
        if (experiment["feature"]["id"] != feature["id"]
                or {row["metric"] for row in experiment["metrics"]} != set(metric_ids)):
            raise ValueError("Existing A/A experiment has unexpected feature or metrics.")
        if experiment["status"] == "completed":
            return experiment
        rollout = experiment["experiment_rollout"]
        expected = [{"multivariate_feature_option": options[0]["id"], "percentage_allocation": 50}]
        if (not rollout["enabled"] or rollout["rollout_percentage"] != 100
                or rollout["feature_state_value"]["value"] != "a"
                or rollout["multivariate_feature_state_values"] != expected
                or rollout["audience"]["segments"]):
            raise ValueError("Existing A/A experiment has an unexpected rollout.")
        return experiment
    return admin.call("POST", admin.experiments, {
        "feature": feature["id"], "name": NAME,
        "hypothesis": "Identical spend50_save10 mechanics in both arms produce zero lift.",
        "metrics": [{"metric": metric_id, "expected_direction": "increase"} for metric_id in metric_ids],
        "experiment_rollout": {
            "enabled": True, "rollout_percentage": 100,
            "feature_state_value": {"type": "string", "value": "a"},
            "multivariate_feature_state_values": [{
                "multivariate_feature_option": options[0]["id"], "percentage_allocation": 50,
            }],
        },
    })


def write_json(path, value):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value, indent=2) + "\n")
    pending.replace(path)


def wait_for_rollout(experiment_id):
    # The SDK may briefly see the cached environment document from before start.
    for _ in range(24):
        probe = FlagsmithAssigner()
        try:
            arms = set()
            for index in range(32):
                flags = probe.client.get_identity_flags(f"aa-readiness-{index}")
                try:
                    flag = flags.get_flag(FLAG)
                except FlagsmithFeatureDoesNotExistError:
                    break
                if (flag.enabled and flag.experiment and flag.experiment.in_experiment
                        and flag.experiment.id == experiment_id):
                    arms.add((flag.variant, flag.value))
            if arms == {("control", "a"), ("b", "b")}:
                return
        finally:
            probe.close()
        time.sleep(5)
    raise ValueError("SDK did not observe both A/A arms in the active rollout.")


def run(admin, output):
    experiment = setup(admin)
    path = f"{admin.experiments}{experiment['id']}/"
    print(f"A/A experiment {experiment['id']} ({experiment['status']})", flush=True)
    report_path = output / "report.json"
    remote_path = output / "flagsmith.json"
    started = output / "enrollment.json"
    output.mkdir(parents=True, exist_ok=True)
    if experiment["status"] == "completed":
        if experiment["rollout_decision"] != "control":
            raise ValueError("A/A experiment completed with an unexpected decision.")
        return
    if experiment["status"] == "created":
        admin.call("POST", path + "start/")
    elif experiment["status"] != "running":
        raise ValueError("Expected a created or running A/A experiment.")
    if not report_path.exists():
        if started.exists():
            raise ValueError("Enrollment was already attempted. Inspect delivery before replaying.")
        wait_for_rollout(experiment["id"])
        with started.open("x") as marker:
            json.dump({"experiment_id": experiment["id"]}, marker)
        base = load_config(ROOT / "examples/weekly_promo.yaml")
        control = base.offers[base.control_key]
        # Flagsmith uses the variant key 'control' for the baseline value 'a'.
        config = replace(base, flag_key=FLAG, variant_key="b", offers={"control": control, "b": control})
        rehearse(config, "flagsmith", 30_000, 14, 11, report_path.with_suffix(".md"))
    report = json.loads(report_path.read_text())
    if (report["instrumentation"]["status"] != "passed"
            or report["instrumentation"]["experiment_id"] != experiment["id"]):
        raise ValueError("A/A instrumentation did not pass for this experiment.")
    if not remote_path.exists():
        # Give accepted event batches time to reach the experiment aggregates.
        time.sleep(60)
        before = admin.call("GET", path + "results/").get("results") or {}
        admin.call("POST", path + "results/refresh/")
        for _ in range(24):
            time.sleep(10)
            snapshot = admin.call("GET", path + "results/")
            result = snapshot.get("results") or {}
            if result.get("as_of") != before.get("as_of") and (result.get("payload") or {}).get("metrics"):
                write_json(remote_path, snapshot)
                break
        else:
            raise ValueError("Flagsmith results refresh timed out.")
    completed = admin.call("POST", path + "complete/", {"rollout_decision": "control"})
    if completed["status"] != "completed" or completed["rollout_decision"] != "control":
        raise ValueError("Flagsmith did not complete the A/A with control.")
    print(f"Completed with control. Evidence is in {output}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "aa-check-runtime")
    args = parser.parse_args()
    if args.apply:
        run(Admin(target()), args.out)
    else:
        print("Dry run. Create or reuse aa_check (a/b) and A/A pipeline check in the configured "
              "environment, allocate 50/50, rehearse identical offers (30,000 shoppers, 14 days, "
              "seed 11), refresh results, then complete with control.")


if __name__ == "__main__":
    main()
