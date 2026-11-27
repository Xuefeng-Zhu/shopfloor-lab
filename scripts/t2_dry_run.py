"""Offline model and HTTP fixtures for the Track 2 runner."""

import hashlib
import json
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from flagsmith import Flagsmith
from flagsmith.analytics import EventProcessorConfig

from shopfloor.agent import ledger
from shopfloor.agent.admin import METRIC_AGGREGATIONS
from shopfloor.agent.llm import TEMPLATE
from shopfloor.rehearsal_backend import FlagsmithRehearsal


class DryRun:
    key = "offline-smoke"
    api = "https://flags.example/api/v1/"
    events_api = "https://events.example/"

    def __init__(self):
        self.feature = None
        self.status = "created"
        self.rollout = None
        self.refreshed = False
        self.decision = None
        self.comments = {}
        self.approval_plan = None

    def restore(self, config, state):
        self.feature = {"id": 10, "name": state["created"]["feature"]}
        self.control = ledger.canonical(config["offers"][config["control_key"]])
        key = config["variant_key"]
        self.option = {"id": 20, "key": key,
                       "string_value": ledger.canonical(config["offers"][key])}
        self.metrics = []
        self.status = "running"
        self.rollout = {
            "enabled": not state.get("kill_applied"),
            "feature_state_value": {"type": "string", "value": self.control},
            "multivariate_feature_state_values": [{"multivariate_feature_option": 20}],
        }

    def generate(self, goal, count):
        return json.dumps([
            {**TEMPLATE, "offers": {**TEMPLATE["offers"], "treatment": {
                "label": f"Spend ${75 + i}, save $12", "threshold": 75 + i, "discount": 12,
            }}}
            for i in range(count)
        ])

    @contextmanager
    def activate(self, args):
        self.approval_plan = args.plan
        self.issue_api = f"/repos/{args.repo}/issues/{args.issue}/comments"
        self.issue_url = f"https://github.com/{args.repo}/issues/{args.issue}"
        with patch.dict("os.environ", {
            "FLAGSMITH_ADMIN_API_URL": self.api.rstrip("/"),
            "FLAGSMITH_API_URL": self.api,
            "FLAGSMITH_ENVIRONMENT_KEY": args.env_key,
            "FLAGSMITH_ENVIRONMENT_ID": self.key,
            "FLAGSMITH_PROJECT_ID": "1",
            "FLAGSMITH_API_TOKEN": "",
            "GITHUB_TOKEN": "",
        }), patch.object(requests.adapters.HTTPAdapter, "send", new=self.send):
            yield

    def assigner(self, config):
        client = Flagsmith(environment_key=self.key, api_url=self.api, enable_events=True,
                           event_processor_config=EventProcessorConfig(events_api_url=self.events_api))
        return FlagsmithRehearsal(config, client)

    def approved_comments(self):
        if self.approval_plan:
            plan = vars(ledger.load_plan(self.approval_plan))
        else:
            with ledger.journal("plans.jsonl") as stream:
                plan = next(row for row in reversed([json.loads(line) for line in stream])
                            if row["event"] == "plan")
        if plan["id"] not in self.comments:
            comment_id = len(self.comments) + 1
            timestamp = (datetime.fromisoformat(plan["created_at"]) + timedelta(seconds=1)).isoformat()
            self.comments[plan["id"]] = {
                "id": comment_id, "html_url": f"{self.issue_url}#issuecomment-{comment_id}",
                "user": {"login": "Xuefeng-Zhu"}, "body": f"approve {plan['sha256'][:8]}",
                "created_at": timestamp, "updated_at": timestamp,
            }
        return list(self.comments.values())

    def identity(self, identifier):
        enrolled = self.status == "running" and self.rollout["enabled"]
        # Guarantee both arms in the readiness probe, and hash the traffic cohort.
        parity = int(hashlib.sha256(identifier.encode()).hexdigest(), 16) % 2
        if "-probe-" in identifier:
            parity = int(identifier.rsplit("-", 1)[1]) % 2
        treatment = enrolled and parity == 1
        return {"flags": [{
            "feature": self.feature, "enabled": enrolled or self.decision == "control",
            "variant": self.option["key"] if treatment else "control",
            "feature_state_value": self.option["string_value"] if treatment else self.control,
            "metadata": {"experiment": {"id": 42, "name": "Offline experiment",
                                        "in_experiment": enrolled}},
        }]}

    def send(self, request, **kwargs):
        url = urlsplit(request.url)
        body = json.loads(request.body) if request.body else None
        method = request.method
        if url.hostname == "api.github.com" and url.path == self.issue_api and method == "GET":
            payload = self.approved_comments()
        elif url.hostname == "flags.example":
            payload = self.flagsmith(method, url.path.removeprefix("/api/v1/"), body)
        elif url.hostname == "events.example" and method == "POST":
            assert body["events"]
            payload = {}
        else:
            raise AssertionError(f"Unexpected offline request {method} {url.hostname}{url.path}")
        response = requests.Response()
        response.status_code = 200
        response.url = request.url
        response.request = request
        response._content = json.dumps(payload).encode()
        return response

    def flagsmith(self, method, path, body):
        match method, path:
            case "GET", "environments/offline-smoke/":
                return {"name": "Smoke", "api_key": self.key, "project": 1}
            case "GET", "environments/offline-smoke/api-keys/":
                return [{"active": True, "key": self.key}]
            case "GET", "environments/offline-smoke/experiment-metrics/":
                return [{"id": i, "event_name": name, "aggregation": aggregation}
                        for i, (name, aggregation) in enumerate(METRIC_AGGREGATIONS.items(), 1)]
            case "POST", "projects/1/features/":
                assert not body["default_enabled"] and self.feature is None
                self.feature = {"id": 10, "name": body["name"]}
                self.control = body["initial_value"]
                return self.feature
            case "POST", "projects/1/features/10/mv-options/":
                self.option = {**body, "id": 20}
                return self.option
            case "POST", "environments/offline-smoke/experiments/":
                assert body["feature"] == self.feature["id"]
                self.rollout = body["experiment_rollout"]
                self.metrics = body["metrics"]
                return {"id": 42}
            case "POST", "environments/offline-smoke/experiments/42/start/":
                assert self.status == "created"
                self.status = "running"
                return {"id": 42, "status": self.status}
            case "GET", "flags/":
                return []
            case "POST", "identities/":
                return self.identity(body["identifier"])
            case "GET", "environments/offline-smoke/experiments/42/":
                return {"feature": self.feature, "status": self.status, "metrics": self.metrics,
                        "experiment_rollout": self.rollout}
            case "GET", "environments/offline-smoke/experiments/42/results/":
                return {"results": {"as_of": "offline-refresh", "payload": {"metrics": [
                    {"metric_id": 2, "inference": {self.option["key"]: {"ci_low": -0.05}}}
                ]}} if self.refreshed else None}
            case "POST", "environments/offline-smoke/experiments/42/results/refresh/":
                self.refreshed = True
                return {}
            case "PATCH", "environments/offline-smoke/experiments/42/rollout/":
                assert self.status == "running" and not body["enabled"]
                self.rollout = body
                return {}
            case "POST", "environments/offline-smoke/experiments/42/complete/":
                assert not self.rollout["enabled"] and body["rollout_decision"] == "control"
                self.status = "completed"
                self.decision = body["rollout_decision"]
                return {"status": self.status, "rollout_decision": self.decision}
            case _:
                raise AssertionError(f"Unexpected offline Flagsmith request {method} {path}")
