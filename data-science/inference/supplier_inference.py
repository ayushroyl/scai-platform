"""Supplier reliability lookup and on-demand scoring interface."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from src.common.config import DEFAULT_PATHS
from src.supplier_analysis.supplier_scoring import (
    compute_supplier_reliability,
    format_supplier_record,
)


class SupplierReliabilityService:
    """Queries precomputed Olist seller reliability scores and explanations."""

    def __init__(self, scores_parquet: Path | None = None) -> None:
        self.parquet_path = scores_parquet or (
            DEFAULT_PATHS.processed_dir / "supplier_reliability_scores.parquet"
        )
        if not self.parquet_path.exists():
            self.df = compute_supplier_reliability()
        else:
            self.df = pd.read_parquet(self.parquet_path)

    def get_supplier_reliability(self, supplier_id: str) -> dict[str, Any]:
        """Return reliability score, risk category, metrics, and risk factors for a seller."""
        match = self.df[self.df["seller_id"].astype(str) == str(supplier_id)]
        if match.empty:
            raise KeyError(f"Unknown supplier_id '{supplier_id}'.")
        return format_supplier_record(match.iloc[0])

    def get_top_risk_suppliers(self, limit: int = 20, min_orders: int = 10) -> list[dict[str, Any]]:
        """Return highest-risk active suppliers for supply chain monitoring."""
        sub = (
            self.df[self.df["historical_order_volume"] >= min_orders]
            .sort_values(["supplier_score", "historical_order_volume"], ascending=[True, False])
            .head(limit)
        )
        return [format_supplier_record(row) for _, row in sub.iterrows()]


def get_supplier_score(supplier_id: str) -> dict[str, Any]:
    """Convenience entrypoint for backend API and agent tool integration."""
    return SupplierReliabilityService().get_supplier_reliability(supplier_id)
