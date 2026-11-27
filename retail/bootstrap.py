"""Create the Retail Store workspace via the Flagsmith Admin API."""
import argparse
import json
import os
from pathlib import Path
import random
import sys
from urllib.parse import parse_qsl, urlsplit

NAME = "Retail Store"
ENVIRONMENTS = ("store-staging", "store-prod")
TRAITS = {
    "store_region": ("west", "east", "central"),
    "store_format": ("supercenter", "neighborhood", "express"),
    "loyalty_tier": ("none", "silver", "gold"),
    "basket_band": ("under_25", "25_50", "over_50"),
}
PROMOS = [
    {"id": "pantry-week", "name": "Pantry Week", "variant": "pantry_10",
     "start": "2026-11-23T00:00:00Z", "end": "2026-11-30T00:00:00Z"},
    {"id": "stock-up", "name": "Stock Up Weekend", "variant": "basket_5",
     "start": "2026-12-04T00:00:00Z", "end": "2026-12-07T00:00:00Z"},
    {"id": "winter-pantry", "name": "Winter Pantry", "variant": "pantry_10",
     "start": "2026-12-14T00:00:00Z", "end": "2026-12-21T00:00:00Z"},
]
CALIBRATION = Path(__file__).resolve().parents[1] / "data" / "calibration.json"


def build_plan(calibration, count=2000, seed=956):
    rng = random.Random(seed)
    segments = [
        (f"{trait}_{value}", trait, "EQUAL", value)
        for trait, values in TRAITS.items() for value in values
    ]
    segments.append(("promo_sensitive", "deal_share", "GREATER_THAN_INCLUSIVE", "0.5"))
    flags = [
        {
            "name": "weekly_promo", "type": "MULTIVARIATE", "default_enabled": True,
            "initial_value": json.dumps({"id": "control", "offer": None}),
            "multivariate_options": [
                {"type": "unicode", "default_percentage_allocation": 25,
                 "string_value": json.dumps({"id": "pantry_10", "offer": "10% off pantry"})},
                {"type": "unicode", "default_percentage_allocation": 25,
                 "string_value": json.dumps({"id": "basket_5", "offer": "$5 off $50"})},
            ],
        },
        {"name": "promo_kill_switch", "default_enabled": False,
         "description": "When enabled, retail clients must suppress weekly_promo offers."},
        {"name": "store_hours_banner", "default_enabled": True,
         "initial_value": json.dumps({"message": "Open daily 8am–10pm"})},
        {"name": "self_checkout_enabled", "default_enabled": False},
        {"name": "loyalty_double_points", "default_enabled": False},
        {"name": "promo_calendar", "default_enabled": True,
         "initial_value": json.dumps({"promos": PROMOS})},
    ]
    overrides = [
        ("self_checkout_enabled", "store_format_supercenter"),
        ("self_checkout_enabled", "store_format_neighborhood"),
        ("loyalty_double_points", "loyalty_tier_gold"),
    ]
    identities = {}
    weights = calibration["household_size_probabilities"]
    for number in range(count):
        size = rng.choices(range(1, len(weights) + 1), weights)[0]
        deal_share = rng.betavariate(*calibration["deal_proneness_beta"])
        identities[f"retail-shopper-{number + 1:04d}"] = {
            "store_region": rng.choice(TRAITS["store_region"]),
            "store_format": rng.choice(TRAITS["store_format"]),
            "loyalty_tier": rng.choices(TRAITS["loyalty_tier"], (55, 30, 15))[0],
            "household_size": size,
            "basket_band": TRAITS["basket_band"][min(size, 3) - 1],
            "deal_share": deal_share,
            "promo_sensitive": deal_share >= 0.5,
        }
    probes = {
        f"retail-probe-{region}-{store_format}-{tier}": {
            "store_region": region, "store_format": store_format, "loyalty_tier": tier,
        }
        for region in TRAITS["store_region"] for store_format in TRAITS["store_format"]
        for tier in ("none", "gold")
    }
    return {
        "organisation": NAME, "project": NAME, "environments": ENVIRONMENTS,
        "segments": segments, "flags": flags, "overrides": overrides,
        "identities": identities, "probes": probes, "seed": seed,
    }


class AdminAPI:
    def __init__(self, base, session):
        self.root = base.rstrip("/")
        url = urlsplit(self.root)
        if url.scheme not in ("http", "https") or not url.hostname or (
            url.username or url.password or url.query or url.fragment
        ):
            raise ValueError("Use an HTTP(S) Flagsmith base URL without credentials, query or fragment")
        if url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Use HTTPS or a loopback tunnel for authenticated bootstrap")
        if not self.root.endswith("/api/v1"):
            self.root += "/api/v1"
        self.session = session

    def request(self, method, path, **kwargs):
        response = self.session.request(
            method, f"{self.root}/{path}", timeout=30, allow_redirects=False, **kwargs
        )
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f"Flagsmith {method} {path} returned HTTP {response.status_code}")
        return response.json()

    def login(self, email, password):
        result = self.request("POST", "auth/login/", json={"email": email, "password": password})
        if not result.get("key"):
            raise RuntimeError("Login did not return an API token. Use FLAGSMITH_ADMIN_TOKEN.")
        self.session.headers["Authorization"] = f"Token {result['key']}"

    def list(self, path, **params):
        seen = set()
        while True:
            page = tuple(sorted(params.items()))
            if page in seen:
                raise RuntimeError("Flagsmith returned a repeated pagination link")
            seen.add(page)
            data = self.request("GET", path, params={"page_size": 200, **params})
            if isinstance(data, list):
                yield from data
                return
            yield from data["results"]
            if not data.get("next"):
                return
            # Rebuild on the configured origin even if a reverse proxy reports an internal URL.
            params = dict(parse_qsl(urlsplit(data["next"]).query))


def ensure(api, path, payload, rows, key="name"):
    existing = next((row for row in rows if row[key] == payload[key]), None)
    return existing if existing is not None else api.request("POST", path, json=payload)


def seed_identities(api, env_path, desired):
    path = f"{env_path}identities/"
    existing = {row["identifier"]: row for row in api.list(path)}
    for identifier, traits in desired.items():
        identity = existing.get(identifier)
        current = set()
        if identity is None:
            identity = api.request("POST", path, json={"identifier": identifier})
        trait_path = f"{path}{identity['id']}/traits/"
        if identifier in existing:
            current = {row["trait_key"] for row in api.list(trait_path)}
        for key, value in traits.items():
            if key in current:
                continue
            kind, field = {
                str: ("unicode", "string_value"), int: ("int", "integer_value"),
                float: ("float", "float_value"), bool: ("bool", "boolean_value"),
            }[type(value)]
            api.request("POST", trait_path, json={"trait_key": key, "value_type": kind, field: value})


def apply_plan(api, plan):
    org = ensure(api, "organisations/", {"name": plan["organisation"]}, api.list("organisations/"))
    project = ensure(api, "projects/", {"name": plan["project"], "organisation": org["id"]},
                     api.list("projects/", organisation=org["id"]))
    project_path = f"projects/{project['id']}/"
    existing_envs = list(api.list("environments/", project=project["id"]))
    envs = [
        ensure(api, "environments/", {"name": name, "project": project["id"]}, existing_envs)
        for name in plan["environments"]
    ]
    segments = {}
    segment_path = f"{project_path}segments/"
    existing_segments = list(api.list(segment_path))
    for name, trait, operator, value in plan["segments"]:
        payload = {"name": name, "rules": [{"type": "ALL", "conditions": [
            {"property": trait, "operator": operator, "value": value},
        ], "rules": []}]}
        segments[name] = ensure(api, segment_path, payload, existing_segments)["id"]

    feature_path = f"{project_path}features/"
    existing_flags = list(api.list(feature_path))
    flags = {
        flag["name"]: ensure(api, feature_path, {"type": "STANDARD", **flag}, existing_flags)["id"]
        for flag in plan["flags"]
    }
    for env in envs:
        env_path = f"environments/{env['api_key']}/"
        overrides = {}
        for flag_name, segment_name in plan["overrides"]:
            feature = flags[flag_name]
            if feature not in overrides:
                overrides[feature] = {
                    row["segment"] for row in api.list(
                        "features/feature-segments/", environment=env["id"], feature=feature
                    )
                }
            segment = segments[segment_name]
            if segment not in overrides[feature]:
                api.request("POST", f"{env_path}features/{feature}/create-segment-override/", json={
                    "enabled": True, "feature_segment": {"segment": segment},
                    "feature_state_value": {"type": "unicode", "string_value": ""},
                })
                overrides[feature].add(segment)
        seed_identities(api, env_path, {**plan["identities"], **plan["probes"]})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.getenv("FLAGSMITH_BASE_URL"))
    parser.add_argument("--calibration", type=Path, default=CALIBRATION)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    plan = build_plan(json.loads(args.calibration.read_text()))
    if args.dry_run:
        summary = {key: value for key, value in plan.items() if key not in ("identities", "probes")}
        summary["identities_per_environment"] = len(plan["identities"])
        summary["sample_identity"] = next(iter(plan["identities"].items()))
        summary["console_probes"] = list(plan["probes"])
        print(json.dumps(summary, indent=2))
        return 0

    token = os.getenv("FLAGSMITH_ADMIN_TOKEN")
    email = os.getenv("FLAGSMITH_ADMIN_EMAIL")
    password = os.getenv("FLAGSMITH_ADMIN_PASSWORD")
    if not args.base_url or not (token or (email and password)):
        parser.error("Set FLAGSMITH_BASE_URL and FLAGSMITH_ADMIN_TOKEN or admin email/password.")

    import requests

    try:
        with requests.Session() as session:
            api = AdminAPI(args.base_url, session)
            if token:
                session.headers["Authorization"] = f"Token {token}"
            else:
                api.login(email, password)
            apply_plan(api, plan)
    except (RuntimeError, ValueError, requests.RequestException) as error:
        print(f"Bootstrap failed: {error}", file=sys.stderr)
        return 1
    print(f"{NAME} ready in {', '.join(ENVIRONMENTS)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
