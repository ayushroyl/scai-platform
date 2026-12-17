"""Adapter for Member 2's Supplier Reliability module (`inference/supplier_inference.py`)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from agentic_ai.adapters.base import ensure_data_science_on_path, get_agentic_logger

logger = get_agentic_logger(__name__)


class SupplierAdapter:
    """Cached adapter around Member 2's `SupplierReliabilityService` (Olist sellers)."""

    def __init__(self, service: Any | None = None) -> None:
        self._service = service

    def _get_service(self) -> Any:
        if self._service is None:
            ensure_data_science_on_path()
            from inference.supplier_inference import SupplierReliabilityService

            self._service = SupplierReliabilityService()
        return self._service

    def evaluate_supplier(
        self,
        supplier_id: str,
        alternatives_limit: int = 3,
        min_orders_for_alt: int = 20,
    ) -> dict[str, Any]:
        """Score a seller and identify higher-scoring Olist seller alternatives."""
        if not supplier_id:
            raise ValueError("supplier_id is required.")

        svc = self._get_service()
        record = svc.get_supplier_reliability(str(supplier_id))

        # Find verified higher-scoring Olist sellers (explicitly noting they are Olist sellers)
        df = svc.df
        alt_df = (
            df[
                (df["seller_id"].astype(str) != str(supplier_id))
                & (df["historical_order_volume"] >= min_orders_for_alt)
                & (df["risk_category"] == "LOW")
                & (df["supplier_score"] > float(record["supplier_score"]))
            ]
            .sort_values(["supplier_score", "historical_order_volume"], ascending=[False, False])
            .head(alternatives_limit)
        )
        alternatives = [
            {
                "supplier_id": str(r["seller_id"]),
                "supplier_score": float(r["supplier_score"]),
                "on_time_delivery_rate": round(float(r["on_time_delivery_rate"]), 4),
                "order_fulfilment_rate": round(float(r["order_fulfilment_rate"]), 4),
                "historical_order_volume": int(r["historical_order_volume"]),
                "source_note": "Olist historical marketplace seller (not an audited manufacturer contract).",
            }
            for _, r in alt_df.iterrows()
        ]

        return {
            "ok": True,
            "supplier": record,
            "alternatives": alternatives,
            "historical_data_used": True,
            "synthetic_data_used": False,
            "caveat": (
                "Scores reflect historical Olist marketplace seller records; not every Olist "
                "seller is a verified manufacturer or contracted B2B supplier."
            ),
        }

    def get_top_risk_suppliers(self, limit: int = 5, min_orders: int = 10) -> list[dict[str, Any]]:
        svc = self._get_service()
        return svc.get_top_risk_suppliers(limit=limit, min_orders=min_orders)


@lru_cache(maxsize=1)
def get_supplier_adapter() -> SupplierAdapter:
    return SupplierAdapter()
