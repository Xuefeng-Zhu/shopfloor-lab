"""Assignment and event delivery for local and Flagsmith runs."""

import hashlib
import json
import math
import os
from typing import Protocol

from flagsmith import Flagsmith
from flagsmith.analytics import EventProcessorConfig
from flagsmith.exceptions import FlagsmithFeatureDoesNotExistError

from .config import ALLOCATION, CATEGORIES, CONTROL, FEATURE, PROMO_CONFIG, VARIANT


class Assigner(Protocol):
    promo_config: dict
    kill_switch: bool
    experiment_id: int | None

    def prepare(self) -> None: ...
    def check_kill_switch(self) -> None: ...
    def variant(self, shopper_id: str, traits: dict | None = None) -> str: ...
    def track(self, event: str, shopper_id: str, value: float | None = None) -> None: ...
    def close(self) -> None: ...


class LocalAssigner:
    promo_config = PROMO_CONFIG
    kill_switch = False
    experiment_id = None

    def prepare(self) -> None:
        pass

    def check_kill_switch(self) -> None:
        pass

    def variant(self, shopper_id: str, traits: dict | None = None) -> str:
        digest = hashlib.blake2b(f"{FEATURE}:{shopper_id}".encode(), digest_size=8).digest()
        return CONTROL if int.from_bytes(digest, "big") < int(ALLOCATION[0] * 2**64) else VARIANT

    def track(self, event: str, shopper_id: str, value: float | None = None) -> None:
        pass

    def close(self) -> None:
        pass


FLUSH_EVERY = 500  # flush synchronously so a fast simulation never overflows the SDK's event buffer


def parse_promo_config(raw: str) -> dict:
    try:
        config = json.loads(raw)
        control, variant = config[CONTROL], config[VARIANT]
        threshold, discount = control["threshold"], control["discount"]
        rate, eligible = variant["multibuy_discount"], variant["eligible"]
        if not all(isinstance(arm["label"], str) and arm["label"].strip()
                   for arm in (control, variant)):
            raise ValueError
        if not all(type(value) in (int, float) and math.isfinite(value)
                   for value in (threshold, discount, rate)):
            raise ValueError
        if not (0 <= discount <= threshold and threshold > 0 and 0 <= rate <= 1):
            raise ValueError
        categories = {category[0] for category in CATEGORIES}
        if not isinstance(eligible, list) or not set(eligible) <= categories:
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ValueError("Invalid promo_config flag value.") from None
    return config


class FlagsmithAssigner:
    def __init__(self, client: Flagsmith | None = None):
        if client is None:
            key = os.environ.get("FLAGSMITH_ENVIRONMENT_KEY")
            if not key:
                raise ValueError("Set FLAGSMITH_ENVIRONMENT_KEY for the Flagsmith backend.")
            event_config = EventProcessorConfig(max_buffer_items=FLUSH_EVERY * 4)
            if events_api_url := os.getenv("FLAGSMITH_EVENTS_API_URL"):
                event_config.events_api_url = events_api_url
            client = Flagsmith(
                environment_key=key,
                api_url=os.environ.get("FLAGSMITH_API_URL"),
                enable_events=True,
                # Local evaluation: one environment-document fetch instead of one API call per shopper.
                enable_local_evaluation=True,
                event_processor_config=event_config,
            )
            # The SDK can fall back to per-identity HTTP when its initial document fetch fails.
            if client._local_evaluation is None:
                client.close()
                raise ValueError("Could not load a Flagsmith environment document for local evaluation.")
        self.client = client
        self.assignments: dict[str, str] = {}
        self._pending = 0
        self.promo_config = PROMO_CONFIG
        self.kill_switch = False
        self.experiment_id = None
        self._prepared = False

    def prepare(self) -> None:
        if self._prepared:
            return
        flags = self.client.get_environment_flags()
        self.kill_switch = flags.get_flag("promo_kill_switch").enabled
        try:
            remote = flags.get_flag("promo_config")
        except FlagsmithFeatureDoesNotExistError:
            remote = None
        if not self.kill_switch and remote is not None and remote.enabled:
            self.promo_config = parse_promo_config(remote.value)
        self._prepared = True

    def check_kill_switch(self) -> None:
        self.prepare()
        if not self.kill_switch:
            flags = self.client.get_environment_flags()
            if flags.get_flag("promo_kill_switch").enabled:
                raise ValueError("Promo kill switch activated during the run. Run ended without a readout.")

    def variant(self, shopper_id: str, traits: dict | None = None) -> str:
        self.check_kill_switch()
        if self.kill_switch:
            return "none"
        if shopper_id not in self.assignments:
            flag = self.client.get_experiment_flag(FEATURE, identifier=shopper_id, traits=traits)
            if (not flag.enabled or not flag.experiment or not flag.experiment.in_experiment
                    or flag.value not in (CONTROL, VARIANT)):
                raise ValueError(f"{shopper_id} has no valid assignment for {FEATURE}.")
            experiment_id = getattr(flag.experiment, "id", None)
            if self.experiment_id is not None and experiment_id != self.experiment_id:
                raise ValueError("The experiment changed during enrollment.")
            self.experiment_id = experiment_id
            self.assignments[shopper_id] = flag.value
            self._tick()
        return self.assignments[shopper_id]

    def track(self, event: str, shopper_id: str, value: float | None = None) -> None:
        if self.kill_switch:
            return
        self.client.track_event(event, identifier=shopper_id, value=value)
        self._tick()

    def _tick(self) -> None:
        self._pending += 1
        if self._pending >= FLUSH_EVERY:
            self.client.flush_events()
            self._pending = 0

    def close(self) -> None:
        try:
            self.client.flush_events()
        finally:
            self.client.close()
