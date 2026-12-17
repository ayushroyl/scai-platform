"""Tests for ML integration adapters, input validation, error handling, and synthetic labels."""

from __future__ import annotations

import pytest

from agentic_ai.adapters.demand_adapter import DemandAdapter
from agentic_ai.adapters.inventory_adapter import InventoryAdapter
from agentic_ai.adapters.routing_adapter import RoutingAdapter
from agentic_ai.adapters.shipment_adapter import ShipmentAdapter
from agentic_ai.adapters.supplier_adapter import SupplierAdapter


class _MockDemandPredictor:
    def predict(self, product_id: str, store_id: str, horizon_days: int = 7) -> dict:
        return {
            "product_id": product_id,
            "store_id": store_id,
            "forecast_horizon_days": horizon_days,
            "predicted_demand": 70.0,
            "model_name": "XGBoost",
            "model_version": "1.0.0",
            "daily_forecasts": [
                {
                    "predicted_demand": 10.0,
                    "prediction_lower": 7.0,
                    "prediction_upper": 13.0,
                    "interval_method": "empirical_validation_residual_quantiles_80pct",
                }
                for _ in range(horizon_days)
            ],
        }


class _FailingPredictor:
    def predict(self, *args, **kwargs):
        raise RuntimeError("Model artifact corrupted")


def test_demand_adapter_validation_and_intervals() -> None:
    adapter = DemandAdapter(predictor=_MockDemandPredictor())
    res = adapter.forecast("FOODS_1_001", "CA_1", horizon_days=7)
    assert res["predicted_demand"] == 70.0
    assert res["prediction_lower_total"] == 49.0
    assert res["prediction_upper_total"] == 91.0
    assert res["synthetic_data_used"] is False

    with pytest.raises(ValueError):
        adapter.forecast("", "CA_1", horizon_days=7)
    with pytest.raises(ValueError):
        adapter.forecast("FOODS_1_001", "CA_1", horizon_days=99)


def test_shipment_adapter_missing_fields_and_failure() -> None:
    class _MockShipPred:
        def predict(self, payload: dict) -> dict:
            return {
                "shipment_id": payload["shipment_id"],
                "delay_probability": 0.81,
                "predicted_delay_flag": True,
                "predicted_delay_days": 2.1,
                "risk_level": "HIGH",
                "top_risk_factors": ["cat__Shipping Mode_Second Class"],
                "model_name": "RandomForest",
                "model_version": "1.0.0",
            }

    adapter = ShipmentAdapter(predictor=_MockShipPred())
    res = adapter.predict_delay({"shipment_id": "SH-10"})
    assert res["risk_level"] == "high"
    assert "scheduled_shipping_days" in res["missing_fields"]

    with pytest.raises(ValueError):
        adapter.predict_delay({})

    failing = ShipmentAdapter(predictor=_FailingPredictor())
    with pytest.raises(RuntimeError):
        failing.predict_delay({"shipment_id": "SH-10"})


def test_inventory_adapter_flags_synthetic_stock_when_missing_live_stock() -> None:
    demand = DemandAdapter(predictor=_MockDemandPredictor())
    inv = InventoryAdapter(demand_adapter=demand)
    # Without current_stock -> must flag synthetic_data_used=True
    syn_res = inv.evaluate_inventory("FOODS_1_001", "CA_1", current_stock=None)
    assert syn_res["synthetic_data_used"] is True

    # With live current_stock -> synthetic_data_used=False
    live_res = inv.evaluate_inventory("FOODS_1_001", "CA_1", current_stock=500.0)
    assert live_res["synthetic_data_used"] is False


def test_routing_adapter_marks_synthetic_data() -> None:
    res = RoutingAdapter().optimise_routes(n_customers=8, time_limit_sec=2)
    assert res["ok"] is True
    assert res["synthetic_data_used"] is True
    assert res["optimised"]["total_distance_km"] <= res["baseline"]["total_distance_km"]


def test_supplier_adapter_rejects_empty_id() -> None:
    with pytest.raises(ValueError):
        SupplierAdapter().evaluate_supplier("")
