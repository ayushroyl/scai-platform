"""Incoming supply chain event schemas and validation rules."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

__all__ = [
    "EventType",
    "EventSource",
    "SeverityLevel",
    "SupplyChainEvent",
]

EventType = Literal[
    "shipment_delayed",
    "supplier_reliability_deteriorated",
    "inventory_below_reorder_point",
    "unexpected_demand_increase",
    "distribution_route_disruption",
    "abnormal_freight_cost",
]

EventSource = Literal[
    "supplier_portal",
    "warehouse_portal",
    "carrier_webhook",
    "weather_api",
    "backend_operational",
    "synthetic_simulator",
]

SeverityLevel = Literal["low", "medium", "high", "critical"]


class SupplyChainEvent(BaseModel):
    """Normalized incoming disruption or operational trigger event."""

    event_id: str = Field(default_factory=lambda: f"EVT-{uuid4().hex[:8].upper()}")
    event_type: EventType
    source: EventSource = "backend_operational"
    is_simulated: bool = False
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    severity_hint: SeverityLevel = "medium"
    idempotency_key: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_id")
    @classmethod
    def _non_empty_event_id(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("event_id must be a non-empty string.")
        return v.strip()

    @field_validator("payload")
    @classmethod
    def _validate_payload_dict(cls, v: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(v, dict):
            raise ValueError("payload must be a JSON object.")
        return v

    def resolved_idempotency_key(self) -> str:
        return self.idempotency_key or self.event_id
