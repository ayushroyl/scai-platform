"""Near-real-time event ingestion, validation, and idempotency service."""

from __future__ import annotations

from typing import Any

from agentic_ai.schemas.events import SupplyChainEvent


class EventIngestionService:
    """Validates incoming events, labels simulated triggers, and prevents duplicate runs."""

    def __init__(self) -> None:
        self._processed_keys: dict[str, dict[str, Any]] = {}

    def ingest(self, raw_event: dict[str, Any] | SupplyChainEvent) -> tuple[SupplyChainEvent, bool]:
        """Validate event and return `(event, is_duplicate)`."""
        event = (
            raw_event
            if isinstance(raw_event, SupplyChainEvent)
            else SupplyChainEvent(**raw_event)
        )
        if event.source == "synthetic_simulator":
            event.is_simulated = True

        key = event.resolved_idempotency_key()
        is_dup = key in self._processed_keys
        return event, is_dup

    def mark_processed(self, event: SupplyChainEvent, workflow_result: dict[str, Any]) -> None:
        self._processed_keys[event.resolved_idempotency_key()] = workflow_result

    def get_cached_result(self, event: SupplyChainEvent) -> dict[str, Any] | None:
        return self._processed_keys.get(event.resolved_idempotency_key())
