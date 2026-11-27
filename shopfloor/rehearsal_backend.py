"""Assignment and instrumentation for rehearsal runs."""

import hashlib
import json
import os
from collections import Counter
from urllib.parse import quote, urljoin, urlsplit
from uuid import uuid4

import requests
from flagsmith import Flagsmith
from flagsmith.analytics import FLAG_EXPOSURE_EVENT
from flagsmith.exceptions import FlagsmithFeatureDoesNotExistError

from .assign import FlagsmithAssigner, LocalAssigner
from .rehearsal_config import RehearsalConfig

EVENTS = (FLAG_EXPOSURE_EVENT, "purchase", "gross_margin", "store_visit")


class OfflineRehearsal(LocalAssigner):
    def __init__(self, config: RehearsalConfig):
        self.config = config
        self.promo_config = config.offers

    def variant(self, shopper_id, traits=None):
        digest = hashlib.blake2b(f"{self.config.flag_key}:{shopper_id}".encode(), digest_size=8)
        return self.config.arms[int(digest.digest()[0] >= 128)]

    def instrumentation(self, counts):
        return {"status": "skipped", "reason": "Offline assignment sends no Flagsmith requests."}


def experiment_metric_pairs(experiment_id):
    environment = os.getenv("FLAGSMITH_ENVIRONMENT_ID")
    token = os.getenv("FLAGSMITH_API_TOKEN")
    if not environment or not token:
        raise ValueError("Set FLAGSMITH_ENVIRONMENT_ID and FLAGSMITH_API_TOKEN to check experiment metrics.")
    base = os.getenv("FLAGSMITH_ADMIN_API_URL", "https://api.flagsmith.com/api/v1").rstrip("/")
    env_path = f"{base}/environments/{quote(environment, safe='')}"
    headers = {"Authorization": f"Token {token}"}

    def get(url):
        try:
            response = requests.get(url, headers=headers, timeout=15, allow_redirects=False)
            if not 200 <= response.status_code < 300:
                raise ValueError(f"Flagsmith Admin API returned HTTP {response.status_code}.")
            return response.json()
        except (requests.RequestException, json.JSONDecodeError):
            raise ValueError("Could not read Flagsmith Admin API experiment metrics.") from None

    experiment = get(f"{env_path}/experiments/{int(experiment_id)}/")
    ids = {row["metric"] for row in experiment["metrics"]}
    pairs = set()
    metrics_url = f"{env_path}/experiment-metrics/"
    url = metrics_url
    visited = set()
    while url and ids:
        if url in visited or urlsplit(url)._replace(query="", fragment="") != urlsplit(metrics_url):
            raise ValueError("Invalid pagination link in Flagsmith Admin API metrics.")
        visited.add(url)
        page = get(url)
        for row in page if isinstance(page, list) else page["results"]:
            if row["id"] in ids:
                ids.remove(row["id"])
                event = (row.get("definition") or {}).get("event", row.get("event_name"))
                if isinstance(event, str):
                    pairs.add((event, row["aggregation"]))
        link = page.get("next") if isinstance(page, dict) else None
        url = urljoin(url, link) if link else None
    return pairs


class FlagsmithRehearsal(FlagsmithAssigner):
    def __init__(self, config: RehearsalConfig, client: Flagsmith | None = None):
        super().__init__(client)
        self.config = config
        self.promo_config = config.offers
        self.namespace = f"shopfloor-rehearsal-{uuid4().hex}"
        self.sent = Counter(dict.fromkeys(EVENTS, 0))
        self.queued = Counter(dict.fromkeys(EVENTS, 0))
        self.unresolved = Counter()
        # Flagsmith SDK 6.7 flush waits for a delivery attempt. Count successful HTTP
        # batches via its events session so rejected or dropped events don't pass.
        self.client._event_processor._session.hooks["response"].append(self._record_delivery)

    def _record_delivery(self, response, *args, **kwargs):
        if 200 <= response.status_code < 300:
            self.sent.update(event["event"] for event in json.loads(response.request.body)["events"])

    def prepare(self):
        pass

    def check_kill_switch(self):
        flags = self.client.get_environment_flags()
        try:
            enabled = flags.get_flag("promo_kill_switch").enabled
        except FlagsmithFeatureDoesNotExistError:
            return
        if enabled:
            raise ValueError("Promo kill switch is on. Run ended without a readout.")

    def variant(self, shopper_id, traits=None):
        self.check_kill_switch()
        identifier = f"{self.namespace}-{shopper_id}"
        try:
            flag = self.client.get_identity_flags(identifier, traits).get_flag(self.config.flag_key)
        except FlagsmithFeatureDoesNotExistError:
            self.unresolved["flag missing"] += 1
            return "none"
        if not flag.enabled or not flag.experiment or not flag.experiment.in_experiment:
            self.unresolved["not enrolled"] += 1
        elif flag.variant not in self.config.arms:
            self.unresolved["unexpected variant key"] += 1
        elif self.experiment_id is not None and flag.experiment.id != self.experiment_id:
            self.unresolved["experiment changed"] += 1
        else:
            self.experiment_id = flag.experiment.id
            self.client.track_exposure_event(
                feature_name=self.config.flag_key, identifier=identifier, value=flag.variant,
                traits=traits, metadata={"experiment_id": self.experiment_id},
            )
            self.assignments[shopper_id] = flag.variant
            self.queued[FLAG_EXPOSURE_EVENT] += 1
            self._tick()
            return flag.variant
        return "none"

    def track(self, event, shopper_id, value=None):
        if shopper_id in self.assignments:
            super().track(event, f"{self.namespace}-{shopper_id}", value)
            self.queued[event] += 1

    def instrumentation(self, counts):
        try:
            if self.experiment_id is None:
                raise ValueError("No Flagsmith experiment resolved.")
            remote = experiment_metric_pairs(self.experiment_id)
            metrics = {
                f"{metric.event}/{metric.aggregation}": (metric.event, metric.aggregation) in remote
                for metric in (self.config.primary, *self.config.guardrails, *self.config.secondary)
            }
            metric_error = None
        except (ValueError, KeyError, TypeError) as error:
            metrics = {}
            metric_error = str(error)
        events_pass = all(self.sent[event] > 0 and self.sent[event] == self.queued[event]
                          for event in EVENTS)
        resolved = bool(self.assignments) and not self.unresolved
        both_served = all(counts.values())
        return {
            "status": "passed" if resolved and both_served and events_pass and metrics and all(metrics.values())
            else "failed",
            "flag_resolved": resolved,
            "both_arms_served": both_served,
            "unresolved": dict(self.unresolved),
            "experiment_id": self.experiment_id,
            "events_sent": dict(self.sent),
            "events_queued": dict(self.queued),
            "metrics_match": metrics,
            "metrics_error": metric_error,
        }
