"""Tests for event schemas, validation, simulated-event labeling, and idempotency."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agentic_ai.schemas.events import SupplyChainEvent
from agentic_ai.services.event_ingestion import EventIngestionService


def test_invalid_event_type_rejected() -> None:
    with pytest.raises(ValidationError):
        SupplyChainEvent(event_type="not_a_real_event", payload={})


def test_empty_event_id_rejected() -> None:
    with pytest.raises(ValidationError):
        SupplyChainEvent(event_id="   ", event_type="shipment_delayed", payload={})


def test_simulated_source_automatically_labeled() -> None:
    svc = EventIngestionService()
    evt, is_dup = svc.ingest(
        {
            "event_type": "shipment_delayed",
            "source": "synthetic_simulator",
            "payload": {"shipment_id": "SH-1"},
        }
    )
    assert evt.is_simulated is True
    assert is_dup is False


def test_duplicate_event_idempotency() -> None:
    svc = EventIngestionService()
    raw = {
        "event_id": "EVT-DUP-1",
        "event_type": "shipment_delayed",
        "idempotency_key": "KEY-123",
        "payload": {"shipment_id": "SH-1"},
    }
    evt1, dup1 = svc.ingest(raw)
    assert dup1 is False
    svc.mark_processed(evt1, {"workflow_id": "WF-1", "status": "awaiting_human_approval"})

    evt2, dup2 = svc.ingest(raw)
    assert dup2 is True
    assert svc.get_cached_result(evt2)["workflow_id"] == "WF-1"
