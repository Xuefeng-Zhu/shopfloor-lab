"""Emit one fixed synthetic cohort to the Shopfloor Smoke experiment."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path

from flagsmith import Flagsmith

SMOKE = "HxwrLNtE6oBEBqGbX4kqPG"
FLAG = "checkout_banner"
CONTROL, VARIANT = "none", "free_shipping_banner"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=int)
    parser.add_argument("--flag", default=FLAG)
    parser.add_argument("--variant", default=VARIANT)
    args = parser.parse_args()
    if os.environ.get("FLAGSMITH_ENVIRONMENT") != SMOKE:
        parser.error("This demo is Smoke-only")
    key, = (line.partition("=")[2].strip().strip("'\042")
            for line in Path(".env.smoke").read_text().splitlines()
            if line.startswith("FLAGSMITH_ENVIRONMENT_KEY="))
    if not key.startswith("ser."):
        parser.error("Expected the Smoke server-side SDK key")
    counts = Counter()
    arms = {}
    client = Flagsmith(environment_key=key, api_url="https://api.flagsmith.com/api/v1/",
                       enable_events=True, enable_local_evaluation=True)
    try:
        # Verify the SDK destination and assignments before emitting any events.
        if client._local_evaluation is None:
            parser.error("Could not load the Smoke environment document")
        cohort = []
        for index in range(2000):
            identity = f"t4-smoke-{args.experiment}-{index:04}"
            flag = client.get_identity_flags(identity).get_flag(args.flag)
            if (not flag.enabled or not flag.experiment or not flag.experiment.in_experiment
                    or flag.experiment.id != args.experiment or not flag.variant
                    or (flag.value, flag.variant) not in ((CONTROL, "control"), (args.variant, args.variant))):
                parser.error("SDK assignment did not match the running Smoke experiment")
            cohort.append((identity, flag.variant, flag.value))
        for index, (identity, arm, value) in enumerate(cohort, 1):
            counts[value] += 1
            arms[value] = arm
            client.track_exposure_event(feature_name=args.flag, identifier=identity, value=arm,
                                        metadata={"experiment_id": args.experiment})
            client.track_event("store_visit", identifier=identity)
            client.track_event("purchase", identifier=identity, value=105 if value == args.variant else 100)
            client.track_event("gross_margin", identifier=identity, value=30)
            if index % 50 == 0:
                client.flush_events()
        client.flush_events()
    finally:
        client.close()
    print(json.dumps({"identities": 2000, "exposures": counts, "warehouse_arms": arms,
                      "events": {event: 2000 for event in ("purchase", "gross_margin", "store_visit")}}))


if __name__ == "__main__":
    main()
