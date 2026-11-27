"""Flagsmith Admin API adapter for approved actions."""

import os
from collections.abc import Iterator
from urllib.parse import quote, urljoin, urlsplit

import requests

from scripts.flagsmith_admin import METRIC_IDS as SHOPFLOOR_METRIC_IDS, PROJECT

from .ledger import Data, Plan, canonical

METRIC_IDS = dict(zip(("purchase", "gross_margin", "store_visit"), SHOPFLOOR_METRIC_IDS))


class AdminHTTPError(ValueError):
    def __init__(self, method: str, status: int) -> None:
        super().__init__(f"Flagsmith {method} failed (HTTP {status}).")
        self.status = status


def target() -> Data:
    return {
        "api": os.getenv("FLAGSMITH_ADMIN_API_URL", "https://api.flagsmith.com/api/v1").rstrip("/"),
        "project": int(os.getenv("FLAGSMITH_PROJECT_ID", str(PROJECT))),
        "environment": os.getenv("FLAGSMITH_ENVIRONMENT_ID", ""),
    }


class Admin:
    def __init__(self, destination: Data) -> None:
        self.api = destination["api"]
        self.features = f"projects/{destination['project']}/features/"
        self.environment = destination["environment"]
        self.base = f"environments/{quote(self.environment, safe='')}"

    @property
    def experiments(self) -> str:
        if not self.environment:
            raise ValueError("Set FLAGSMITH_ENVIRONMENT_ID.")
        return f"{self.base}/experiments/"

    def call(self, method: str, path: str, body: Data | None = None) -> Data | list | None:
        headers = {}
        if token := os.getenv("FLAGSMITH_API_TOKEN"):
            headers["Authorization"] = f"Token {token}"
        try:
            response = requests.request(method, f"{self.api}/{path}", json=body,
                                        headers=headers, timeout=30, allow_redirects=False)
        except requests.RequestException:
            raise ValueError(f"Flagsmith {method} could not reach the Admin API.") from None
        if not 200 <= response.status_code < 300:
            raise AdminHTTPError(method, response.status_code)
        return response.json() if response.content else None

    def listing(self, path: str) -> Iterator[Data]:
        endpoint = f"{self.api}/{path}"
        expected = urlsplit(endpoint)._replace(query="", fragment="")
        visited = set()
        while path:
            if path in visited:
                raise ValueError("Flagsmith returned a repeated pagination link.")
            visited.add(path)
            page = self.call("GET", path)
            if isinstance(page, list):
                yield from page
                return
            yield from page["results"]
            if not page.get("next"):
                return
            parsed = urlsplit(urljoin(endpoint, page["next"]))
            if parsed._replace(query="", fragment="") != expected:
                raise ValueError("Flagsmith returned an unexpected pagination link.")
            path = path.split("?", 1)[0] + "?" + parsed.query

    def state(self, feature_id: int) -> Data:
        if not self.environment:
            raise ValueError("Set FLAGSMITH_ENVIRONMENT_ID.")
        states = [state for state in self.listing(f"{self.base}/featurestates/?feature={feature_id}")
                  if state["feature"] == feature_id and state["identity"] is None
                  and state["feature_segment"] is None]
        if len(states) != 1:
            raise ValueError(f"Expected one environment state for feature {feature_id}.")
        return states[0]

    def create_experiment(self, plan: Plan) -> Data:
        params = plan.params
        config = params["config"]
        path = self.experiments
        control = canonical(config["offers"][config["control_key"]])
        variant = canonical(config["offers"][config["variant_key"]])
        feature = self.call("POST", self.features, {
            "name": f"{config['flag_key']}_agent_{plan.id}", "type": "MULTIVARIATE",
            "default_enabled": False, "initial_value": control,
            "multivariate_options": [{
                "type": "unicode", "string_value": variant,
                "key": config["variant_key"], "default_percentage_allocation": 0,
            }],
        })
        options = feature.get("multivariate_options") or list(
            self.listing(f"{self.features}{feature['id']}/mv-options/"))
        option, = [row for row in options if row["key"] == config["variant_key"]]
        metrics = [config["primary"], *config["guardrails"], *config.get("secondary", [])]
        experiment = self.call("POST", path, {
            "feature": feature["id"], "name": f"Shopfloor Agent {plan.id}",
            "hypothesis": canonical({"goal": params["goal"], "rehearsal": config}),
            "metrics": [{"metric": METRIC_IDS[row["event"]],
                         "expected_direction": ("not_decrease" if row["direction"] == "increase"
                                                else "not_increase")
                         if row in config["guardrails"] else row["direction"]} for row in metrics],
            "experiment_rollout": {
                "enabled": True, "rollout_percentage": 100,
                "feature_state_value": {"type": "string", "value": control},
                "multivariate_feature_state_values": [
                    {"multivariate_feature_option": option["id"], "percentage_allocation": 50}],
            },
        })
        if params["start"]:
            experiment = self.call("POST", f"{path}{experiment['id']}/start/")
        return {"experiment_id": experiment["id"], "feature": feature["name"],
                "status": experiment["status"]}

    def execute(self, plan: Plan) -> Data:
        params = plan.params
        action = plan.action
        if action == "create_experiment":
            return self.create_experiment(plan)
        if action in ("set_promo_config", "kill_switch_on", "kill_switch_off"):
            name = "promo_config" if action == "set_promo_config" else "promo_kill_switch"
            flag = next((row for row in self.listing(self.features + f"?search={name}")
                         if row["name"] == name), None)
            if flag is None:
                raise ValueError(f"Flagsmith flag {name} was not found.")
            state = self.state(flag["id"])
            body = ({"enabled": True, "feature_state_value": {
                "type": "unicode", "string_value": canonical(params["config"])}}
                if name == "promo_config" else {"enabled": action == "kill_switch_on"})
            states = "features" if name == "promo_config" else self.base
            self.call("PATCH", f"{states}/featurestates/{state['id']}/", body)
            return {"flag": name, "enabled": body["enabled"]}

        experiment_id = params["experiment_id"]
        path = f"{self.experiments}{experiment_id}/"
        if action == "ship_winner":
            decision = {"rollout_decision": params["winner"]}
            if params["winner"] == "variant":
                decision["rollout_variant"] = params["variant_id"]
            experiment = self.call("POST", f"{path}complete/", decision)
            if experiment["status"] != "completed":
                raise ValueError("Flagsmith did not complete the experiment.")
            return {"experiment_id": experiment_id, "status": experiment["status"]}

        if action != "archive_variant":
            raise ValueError(f"Unsupported action {action!r}.")

        # Flagsmith exposes allocation for variants. Preserve the option and its result history.
        experiment = self.call("GET", path)
        expected = "variant" if params["loser"] == "control" else "control"
        if experiment["status"] != "completed" or experiment["rollout_decision"] != expected:
            raise ValueError("Archive requires a completed rollout with the specified losing arm.")
        state = self.state(experiment["feature"]["id"])
        weights = state["multivariate_feature_state_values"]
        winner_id = experiment.get("rollout_variant")
        if expected == "variant" and not any(
            row["multivariate_feature_option"] == winner_id for row in weights
        ):
            raise ValueError("Shipped option is missing from the environment state.")
        allocations = [
            {"multivariate_feature_option": row["multivariate_feature_option"],
             "percentage_allocation": 100 if expected == "variant" and
             row["multivariate_feature_option"] == winner_id else 0}
            for row in weights
        ]
        if allocations:
            self.call("PATCH", f"features/featurestates/{state['id']}/",
                      {"multivariate_feature_state_values": allocations})
        return {"experiment_id": experiment_id, "archived_arm": params["loser"]}
