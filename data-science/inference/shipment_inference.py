"""Structured inference interface for Shipment Delay Prediction."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from src.common.config import DEFAULT_PATHS
from src.common.schemas import ShipmentDelayPrediction


def _classify_risk(delay_probability: float) -> str:
    if delay_probability >= 0.70:
        return "HIGH"
    if delay_probability >= 0.40:
        return "MEDIUM"
    return "LOW"


class ShipmentDelayPredictor:
    """Loads saved shipment delay classifier/regressor and scores new shipment requests."""

    def __init__(self, model_dir: Path | None = None) -> None:
        self.model_dir = model_dir or (DEFAULT_PATHS.models_dir / "shipment_delay")
        clf_path = self.model_dir / "shipment_classifier.joblib"
        reg_path = self.model_dir / "shipment_regressor.joblib"
        if not clf_path.exists() or not reg_path.exists():
            raise FileNotFoundError(
                f"Trained shipment delay artifacts missing in '{self.model_dir}'."
            )
        self.classifier = joblib.load(clf_path)
        self.regressor = joblib.load(reg_path)
        self.features = json.loads(
            (self.model_dir / "feature_list.json").read_text(encoding="utf-8")
        )
        self.metadata = json.loads(
            (self.model_dir / "model_metadata.json").read_text(encoding="utf-8")
        )
        self.top_risk_factors = json.loads(
            (self.model_dir / "top_risk_factors.json").read_text(encoding="utf-8")
        )

    def predict(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Predict delay probability, delay days, and risk tier for a shipment record."""
        if not payload or "shipment_id" not in payload:
            raise ValueError("Prediction request must include 'shipment_id'.")

        order_dt_raw = payload.get("order_date")
        if order_dt_raw:
            dt = pd.to_datetime(order_dt_raw)
        else:
            dt = pd.Timestamp.utcnow()

        row = {
            "Days for shipment (scheduled)": payload.get("scheduled_shipping_days"),
            "Order Item Quantity": payload.get("order_item_quantity"),
            "Order Item Product Price": payload.get("product_price"),
            "Order Item Discount Rate": payload.get("discount_rate", 0.0),
            "Sales": payload.get("sales"),
            "Latitude": payload.get("latitude"),
            "Longitude": payload.get("longitude"),
            "order_dayofweek": int(dt.dayofweek),
            "order_month": int(dt.month),
            "order_hour": int(dt.hour),
            "is_weekend": int(dt.dayofweek >= 5),
            "Shipping Mode": payload.get("shipping_mode", "Standard Class"),
            "Type": payload.get("payment_type", "DEBIT"),
            "Market": payload.get("market", "LATAM"),
            "Order Region": payload.get("order_region", "South America"),
            "Customer Segment": payload.get("customer_segment", "Consumer"),
            "Department Name": payload.get("department_name", "Fan Shop"),
            "Category Name": payload.get("category_name", "Cleats"),
        }
        all_cols = (
            self.features["numeric_features"] + self.features["categorical_features"]
        )
        x_df = pd.DataFrame([row])[all_cols]

        prob = float(self.classifier.predict_proba(x_df)[:, 1][0])
        delay_days = float(self.regressor.predict(x_df)[0])
        risk_level = _classify_risk(prob)

        # Surface human-readable top drivers
        factor_names = [f["feature"] for f in self.top_risk_factors[:5]]
        result = ShipmentDelayPrediction(
            shipment_id=str(payload["shipment_id"]),
            delay_probability=round(prob, 4),
            predicted_delay_flag=prob >= 0.5,
            predicted_delay_days=round(delay_days, 2),
            risk_level=risk_level,
            top_risk_factors=factor_names,
            model_name=self.metadata["classifier_name"],
            model_version=self.metadata["model_version"],
        )
        return result.model_dump()


def predict_shipment_delay(payload: dict[str, Any]) -> dict[str, Any]:
    """Convenience entrypoint for backend/agent integration."""
    return ShipmentDelayPredictor().predict(payload)
