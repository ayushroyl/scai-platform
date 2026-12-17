"""Adapter for Member 2's Demand Forecasting module (`inference/demand_inference.py`)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from agentic_ai.adapters.base import ensure_data_science_on_path, get_agentic_logger

logger = get_agentic_logger(__name__)


class DemandAdapter:
    """Cached adapter around Member 2's `DemandForecastPredictor`."""

    def __init__(self, predictor: Any | None = None) -> None:
        self._predictor = predictor

    def _get_predictor(self) -> Any:
        if self._predictor is None:
            ensure_data_science_on_path()
            from inference.demand_inference import DemandForecastPredictor

            self._predictor = DemandForecastPredictor()
        return self._predictor

    def forecast(
        self,
        product_id: str,
        store_id: str,
        horizon_days: int = 7,
    ) -> dict[str, Any]:
        """Run demand forecast and preserve prediction intervals and metadata."""
        if not product_id or not store_id:
            raise ValueError("Both 'product_id' and 'store_id' are required for demand forecasting.")
        if not (1 <= int(horizon_days) <= 28):
            raise ValueError("horizon_days must be between 1 and 28.")

        predictor = self._get_predictor()
        raw = predictor.predict(
            product_id=str(product_id),
            store_id=str(store_id),
            horizon_days=int(horizon_days),
        )
        daily = raw.get("daily_forecasts", [])
        interval_method = daily[0].get("interval_method") if daily else None
        lower_sum = round(sum(float(d.get("prediction_lower") or 0.0) for d in daily), 2)
        upper_sum = round(sum(float(d.get("prediction_upper") or 0.0) for d in daily), 2)

        return {
            "ok": True,
            "product_id": raw["product_id"],
            "store_id": raw["store_id"],
            "forecast_horizon_days": raw["forecast_horizon_days"],
            "predicted_demand": raw["predicted_demand"],
            "prediction_lower_total": lower_sum,
            "prediction_upper_total": upper_sum,
            "interval_method": interval_method,
            "model_name": raw["model_name"],
            "model_version": raw["model_version"],
            "daily_forecasts": daily,
            "historical_data_used": True,
            "synthetic_data_used": False,
        }


@lru_cache(maxsize=1)
def get_demand_adapter() -> DemandAdapter:
    return DemandAdapter()
