"""Create the Shopfloor Lab metrics and experiment in one Flagsmith environment.

Idempotent: reuses metrics/experiments that already exist by name.

Usage:
  FLAGSMITH_API_TOKEN=... python scripts/setup_experiment.py --env <client env key> [--feature-id N --variant-id N] [--start]

FLAGSMITH_API_TOKEN is your Flagsmith user API token (Account > Keys); it is sent
as "Authorization: Token <token>". Never commit it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

API = os.environ.get("FLAGSMITH_ADMIN_API_URL", "https://api.flagsmith.com/api/v1")

METRICS = [
    {"name": "Net revenue per shopper", "description": "Sum of net purchase revenue after promo discount, USD",
     "aggregation": "sum", "direction": "up", "definition": {"version": 1, "event": "purchase"}},
    {"name": "Gross margin per shopper", "description": "Guardrail: sum of gross margin after discount, USD",
     "aggregation": "sum", "direction": "up", "definition": {"version": 1, "event": "gross_margin"}},
    {"name": "Store visit", "description": "Shopper visited the store at least once",
     "aggregation": "occurrence", "direction": "up", "definition": {"version": 1, "event": "store_visit"}},
]
EXPERIMENT_NAME = "Weekly promo: spend $50 save $10 vs second item half price"
HYPOTHESIS = ("Second-item-half-price (bogo_half) raises net revenue per exposed shopper by at least 3% "
              "versus spend-$50-save-$10, without lowering gross margin per exposed shopper by more than 1%.")


def call(method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(f"{API}/{path.lstrip('/')}", method=method)
    req.add_header("Content-Type", "application/json")
    token = os.environ.get("FLAGSMITH_API_TOKEN")
    if token:
        req.add_header("Authorization", f"Token {token}")
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(req, data=data) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else None


def results(payload):
    return payload["results"] if isinstance(payload, dict) and "results" in payload else payload


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--env", required=True, help="environment (client) key")
    p.add_argument("--feature-id", type=int, required=True)
    p.add_argument("--variant-id", type=int, required=True, help="multivariate option id of bogo_half")
    p.add_argument("--start", action="store_true")
    a = p.parse_args()

    base = f"environments/{a.env}"
    wh = call("GET", f"{base}/warehouse-connections/")
    if not wh:
        print("No warehouse connection on this environment; connect one first.", file=sys.stderr)
        return 1

    existing = {m["name"]: m for m in results(call("GET", f"{base}/experiment-metrics/"))}
    ids = []
    for m in METRICS:
        metric = existing.get(m["name"]) or call("POST", f"{base}/experiment-metrics/", m)
        ids.append(metric["id"])
        print(f"metric {metric['id']}: {m['name']}")

    exps = {e["name"]: e for e in results(call("GET", f"{base}/experiments/"))}
    exp = exps.get(EXPERIMENT_NAME) or call("POST", f"{base}/experiments/", {
        "feature": a.feature_id, "name": EXPERIMENT_NAME, "hypothesis": HYPOTHESIS,
        "metrics": [{"metric": i, "expected_direction": "increase"} for i in ids],
        "experiment_rollout": {
            "enabled": True, "rollout_percentage": 100,
            "feature_state_value": {"type": "string", "value": "spend50_save10"},
            "multivariate_feature_state_values": [
                {"multivariate_feature_option": a.variant_id, "percentage_allocation": 50}],
        },
    })
    print(f"experiment {exp['id']}: status={exp['status']}")
    if a.start and exp["status"] == "created":
        call("POST", f"{base}/experiments/{exp['id']}/start/")
        exp = call("GET", f"{base}/experiments/{exp['id']}/")
        print(f"experiment {exp['id']}: status={exp['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
