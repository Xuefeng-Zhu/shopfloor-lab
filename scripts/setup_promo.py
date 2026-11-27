"""Create the promo flags and shopper segments by name."""

import argparse
import json
from pathlib import Path
import sys

from flagsmith_admin import call, listing, project_argument

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shopfloor.config import PROMO_CONFIG


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    project_argument(parser)
    args = parser.parse_args()
    features = [
        {"name": "promo_config", "type": "STANDARD", "default_enabled": True,
         "initial_value": json.dumps(PROMO_CONFIG, separators=(",", ":"))},
        {"name": "promo_kill_switch", "type": "STANDARD", "default_enabled": False},
    ]
    segments = [
        {"name": name, "rules": [{"type": "ALL", "conditions": [
            {"property": trait, "operator": operator, "value": value}
        ]}]}
        for name, trait, operator, value in (
            ("multibuy_lovers", "deal_type", "EQUAL", "multibuy"),
            ("large_households", "household_size", "GREATER_THAN_INCLUSIVE", "4"),
        )
    ]
    for resource, definitions in (("features", features), ("segments", segments)):
        path = f"projects/{args.project}/{resource}/"
        existing = {item["name"]: item for item in listing(path)}
        for definition in definitions:
            name = definition["name"]
            item = existing.get(name)
            if item is None and args.apply:
                item = call("POST", path, definition)
            print(f"{name} id={item['id']}" if item else f"Would create {name}")


if __name__ == "__main__":
    main()
