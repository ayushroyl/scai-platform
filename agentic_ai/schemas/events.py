"""Incoming supply chain event schemas and validation rules."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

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

_EVENT_TYPE_ALIASES: dict[str, str] = {
    "SHIPMENT_DELAYED": "shipment_delayed",
    "INVENTORY_LOW": "inventory_below_reorder_point",
    "INVENTORY_BELOW_REORDER_POINT": "inventory_below_reorder_point",
    "SUPPLIER_RISK_INCREASED": "supplier_reliability_deteriorated",
    "SUPPLIER_RELIABILITY_DETERIORATED": "supplier_reliability_deteriorated",
    "DEMAND_SPIKE": "unexpected_demand_increase",
    "UNEXPECTED_DEMAND_INCREASE": "unexpected_demand_increase",
    "ROUTE_DISRUPTION": "distribution_route_disruption",
    "DISTRIBUTION_ROUTE_DISRUPTION": "distribution_route_disruption",
    "ANOMALY_DETECTED": "abnormal_freight_cost",
    "ABNORMAL_FREIGHT_COST": "abnormal_freight_cost",
}

_SOURCE_ALIASES: dict[str, str] = {
    "synthetic_demo": "synthetic_simulator",
    "warehouse": "warehouse_portal",
    "supplier": "supplier_portal",
    "carrier": "carrier_webhook",
    "weather": "weather_api",
    "backend": "backend_operational",
}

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

    @model_validator(mode="before")
    @classmethod
    def _normalize_external_fields(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        raw_type = out.get("event_type")
        if isinstance(raw_type, str):
            norm_type = _EVENT_TYPE_ALIASES.get(raw_type.strip().upper())
            if norm_type:
                out["event_type"] = norm_type

        if "source" not in out and "event_source" in out:
            out["source"] = out.pop("event_source")
        raw_src = out.get("source")
        if isinstance(raw_src, str) and raw_src.strip().lower() in _SOURCE_ALIASES:
            out["source"] = _SOURCE_ALIASES[raw_src.strip().lower()]

        payload = dict(out.get("payload") or {})
        for key in (
            "shipment_id",
            "order_id",
            "product_id",
            "store_id",
            "warehouse_id",
            "supplier_id",
            "current_stock",
            "in_transit_qty",
            "lead_time_days",
            "dependent_order_ids",
            "scheduled_shipping_days",
            "shipping_mode",
            "n_customers",
        ):
            if key in out and key not in payload:
                payload[key] = out.pop(key)
        out["payload"] = payload
        return out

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
