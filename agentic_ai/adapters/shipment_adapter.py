"""Adapter for Member 2's Shipment Delay Prediction module (`inference/shipment_inference.py`)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from agentic_ai.adapters.base import ensure_data_science_on_path, get_agentic_logger

logger = get_agentic_logger(__name__)


class ShipmentAdapter:
    """Cached adapter around Member 2's `ShipmentDelayPredictor`."""

    def __init__(self, predictor: Any | None = None) -> None:
        self._predictor = predictor

    def _get_predictor(self) -> Any:
        if self._predictor is None:
            ensure_data_science_on_path()
            from inference.shipment_inference import ShipmentDelayPredictor

            self._predictor = ShipmentDelayPredictor()
        return self._predictor

    def predict_delay(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate shipment fields, invoke Member 2's predictor, and normalize output."""
        if not isinstance(payload, dict) or not payload.get("shipment_id"):
            raise ValueError("Shipment payload must include a non-empty 'shipment_id'.")

        expected_fields = [
            "scheduled_shipping_days",
            "shipping_mode",
            "order_item_quantity",
            "product_price",
            "sales",
            "latitude",
            "longitude",
        ]
        missing = [f for f in expected_fields if payload.get(f) is None]

        predictor = self._get_predictor()
        raw = predictor.predict(payload)
        return {
            "ok": True,
            "shipment_id": raw["shipment_id"],
            "delay_probability": float(raw["delay_probability"]),
            "predicted_delay_flag": bool(raw["predicted_delay_flag"]),
            "predicted_delay_days": float(raw["predicted_delay_days"]),
            "risk_level": str(raw["risk_level"]).lower(),
            "top_risk_factors": list(raw.get("top_risk_factors", [])),
            "model_name": raw["model_name"],
            "model_version": raw["model_version"],
            "missing_fields": missing,
            "historical_data_used": True,
            "synthetic_data_used": False,
        }


@lru_cache(maxsize=1)
def get_shipment_adapter() -> ShipmentAdapter:
    return ShipmentAdapter()
