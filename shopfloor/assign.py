"""Assignment and event delivery for local and Flagsmith runs."""

import hashlib
import os
from typing import Protocol

from flagsmith import Flagsmith
from flagsmith.analytics import EventProcessorConfig

from .config import ALLOCATION, CONTROL, FEATURE, VARIANT


class Assigner(Protocol):
    def variant(self, shopper_id: str) -> str: ...
    def track(self, event: str, shopper_id: str, value: float | None = None) -> None: ...
    def close(self) -> None: ...


class LocalAssigner:
    def variant(self, shopper_id: str) -> str:
        digest = hashlib.blake2b(f"{FEATURE}:{shopper_id}".encode(), digest_size=8).digest()
        return CONTROL if int.from_bytes(digest, "big") < int(ALLOCATION[0] * 2**64) else VARIANT

    def track(self, event: str, shopper_id: str, value: float | None = None) -> None:
        pass

    def close(self) -> None:
        pass


class FlagsmithAssigner:
    def __init__(self, client: Flagsmith | None = None):
        if client is None:
            key = os.environ.get("FLAGSMITH_ENVIRONMENT_KEY")
            if not key:
                raise ValueError("Set FLAGSMITH_ENVIRONMENT_KEY for the Flagsmith backend.")
            client = Flagsmith(
                environment_key=key,
                api_url=os.environ.get("FLAGSMITH_API_URL"),
                enable_events=True,
                event_processor_config=EventProcessorConfig(max_buffer_items=500),
            )
        self.client = client
        self.assignments: dict[str, str] = {}

    def variant(self, shopper_id: str) -> str:
        if shopper_id not in self.assignments:
            flag = self.client.get_experiment_flag(FEATURE, identifier=shopper_id)
            if (not flag.enabled or not flag.experiment or not flag.experiment.in_experiment
                    or flag.value not in (CONTROL, VARIANT)):
                raise ValueError(f"{shopper_id} has no valid assignment for {FEATURE}.")
            self.assignments[shopper_id] = flag.value
        return self.assignments[shopper_id]

    def track(self, event: str, shopper_id: str, value: float | None = None) -> None:
        self.client.track_event(event, identifier=shopper_id, value=value)

    def close(self) -> None:
        try:
            self.client.flush_events()
        finally:
            self.client.close()
