"""Adapter for Member 2's Anomaly Detection module (`src/anomaly_detection/anomaly_detector.py`)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from agentic_ai.adapters.base import DATA_SCIENCE_DIR, ensure_data_science_on_path


class AnomalyAdapter:
    """Adapter that scores single events or batches using Member 2's anomaly detectors."""

    def __init__(self, models_dir: Path | None = None) -> None:
        self._models_dir = models_dir or (DATA_SCIENCE_DIR / "models" / "anomaly_detection")
        self._loaded_bundles: dict[str, dict[str, Any]] = {}

    def _get_bundle(self, domain: str) -> dict[str, Any] | None:
        file_map = {
            "shipment_order": "shipment_order_anomaly_detector.joblib",
            "shipping_cost": "shipping_cost_anomaly_detector.joblib",
            "product_demand": "demand_anomaly_detector.joblib",
        }
        fname = file_map.get(domain)
        if not fname:
            return None
        if domain not in self._loaded_bundles:
            path = self._models_dir / fname
            if path.exists():
                self._loaded_bundles[domain] = joblib.load(path)
        return self._loaded_bundles.get(domain)

    def score_shipment_order(self, entity_id: str, features: dict[str, float]) -> dict[str, Any]:
        """Score a single shipment/order record against the saved IsolationForest bundle."""
        bundle = self._get_bundle("shipment_order")
        if bundle is None:
            return {
                "ok": False,
                "entity_id": entity_id,
                "anomaly_detected": False,
                "reason": "Saved anomaly detector artifact not found.",
            }
        cols = bundle["feature_cols"]
        missing = [c for c in cols if c not in features]
        if missing:
            return {
                "ok": False,
                "entity_id": entity_id,
                "anomaly_detected": False,
                "missing_fields": missing,
            }
        x = np.array([[float(features[c]) for c in cols]], dtype=float)
        x_scaled = bundle["scaler"].transform(x)
        iso = bundle["isolation_forest"]
        pred = int(iso.predict(x_scaled)[0]) == -1
        score = round(float(-iso.score_samples(x_scaled)[0]), 4)
        return {
            "ok": True,
            "entity_id": entity_id,
            "anomaly_detected": pred,
            "anomaly_score": score,
            "interpretation_note": (
                "Statistical outlier flag for human/agent review; not confirmed disruption."
            ),
        }

    def detect_batch(
        self,
        df: pd.DataFrame,
        id_col: str,
        entity_type: str,
        feature_cols: list[str],
        anomaly_type_label: str,
    ) -> list[dict[str, Any]]:
        ensure_data_science_on_path()
        from src.anomaly_detection.anomaly_detector import detect_multivariate_anomalies

        return detect_multivariate_anomalies(
            df=df,
            id_col=id_col,
            entity_type=entity_type,
            feature_cols=feature_cols,
            anomaly_type_label=anomaly_type_label,
        )


@lru_cache(maxsize=1)
def get_anomaly_adapter() -> AnomalyAdapter:
    return AnomalyAdapter()
