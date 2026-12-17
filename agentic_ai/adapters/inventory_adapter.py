"""Adapter for Member 2's Inventory Optimisation & Demand Forecasting modules."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from agentic_ai.adapters.base import DATA_SCIENCE_DIR, ensure_data_science_on_path
from agentic_ai.adapters.demand_adapter import DemandAdapter, get_demand_adapter


class InventoryAdapter:
    """Combines DemandAdapter forecasts with Member 2's EOQ/ROP/SafetyStock formulas."""

    def __init__(
        self,
        demand_adapter: DemandAdapter | None = None,
        synthetic_inventory_csv: Path | None = None,
    ) -> None:
        self._demand_adapter = demand_adapter or get_demand_adapter()
        self._synthetic_csv = synthetic_inventory_csv or (
            DATA_SCIENCE_DIR / "datasets" / "synthetic" / "synthetic_inventory_levels.csv"
        )
        self._synthetic_cache: pd.DataFrame | None = None

    def _load_synthetic_row(self, product_id: str, store_id: str) -> dict[str, Any] | None:
        if not self._synthetic_csv.exists():
            return None
        if self._synthetic_cache is None:
            self._synthetic_cache = pd.read_csv(self._synthetic_csv)
        match = self._synthetic_cache[
            (self._synthetic_cache["item_id"].astype(str) == str(product_id))
            & (self._synthetic_cache["store_id"].astype(str) == str(store_id))
        ]
        if match.empty:
            return None
        return match.iloc[0].to_dict()

    def evaluate_inventory(
        self,
        product_id: str,
        store_id: str,
        current_stock: float | None = None,
        in_transit_qty: float = 0.0,
        lead_time_days: float | None = None,
        lead_time_std_days: float | None = None,
        unit_cost: float = 5.0,
        ordering_cost: float = 50.0,
        holding_rate: float = 0.20,
        service_level: float = 0.95,
        horizon_days: int = 7,
    ) -> dict[str, Any]:
        """Compute EOQ, Safety Stock, ROP, and stockout risk; label synthetic vs live stock."""
        ensure_data_science_on_path()
        from src.inventory_optimisation.inventory_engine import (
            compute_eoq,
            compute_reorder_point,
            compute_safety_stock,
            estimate_stockout_risk,
        )

        missing_fields: list[str] = []
        synthetic_used = False
        resolved_stock = current_stock
        resolved_lt = lead_time_days
        resolved_lt_std = lead_time_std_days

        if resolved_stock is None:
            syn_row = self._load_synthetic_row(product_id, store_id)
            synthetic_used = True
            if syn_row is not None:
                resolved_stock = float(syn_row["synthetic_stock_on_hand"])
                if resolved_lt is None:
                    resolved_lt = float(syn_row.get("assumed_lead_time_days", 5.0))
                if resolved_lt_std is None:
                    resolved_lt_std = float(syn_row.get("assumed_lead_time_std_days", 1.0))
            else:
                resolved_stock = 0.0
                missing_fields.append("current_stock")

        lead_time_days = float(resolved_lt if resolved_lt is not None else 5.0)
        lead_time_std_days = float(resolved_lt_std if resolved_lt_std is not None else 1.0)

        if resolved_stock < 0 or in_transit_qty < 0:
            raise ValueError("Stock quantities must be non-negative.")

        forecast = self._demand_adapter.forecast(
            product_id=product_id,
            store_id=store_id,
            horizon_days=horizon_days,
        )
        daily_vals = [float(d["predicted_demand"]) for d in forecast["daily_forecasts"]]
        avg_daily = float(np.mean(daily_vals)) if daily_vals else 0.0
        demand_std = float(np.std(daily_vals, ddof=0)) if len(daily_vals) > 1 else avg_daily * 0.25

        eoq = compute_eoq(
            annual_demand=avg_daily * 365.0,
            ordering_cost=ordering_cost,
            unit_cost=unit_cost,
            holding_rate=holding_rate,
        )
        ss = compute_safety_stock(
            avg_daily_demand=avg_daily,
            demand_std=demand_std,
            lead_time_days=lead_time_days,
            lead_time_std_days=lead_time_std_days,
            service_level=service_level,
        )
        rop = compute_reorder_point(avg_daily, lead_time_days, ss)
        net_available = float(resolved_stock) + float(in_transit_qty)
        rec_qty = round(eoq, 2) if net_available <= rop else 0.0
        risk_prob, risk_level = estimate_stockout_risk(
            current_stock=net_available,
            avg_daily_demand=avg_daily,
            demand_std=demand_std,
            lead_time_days=lead_time_days,
            lead_time_std_days=lead_time_std_days,
        )

        return {
            "ok": True,
            "product_id": str(product_id),
            "store_id": str(store_id),
            "on_hand_stock": round(float(resolved_stock), 2),
            "in_transit_qty": round(float(in_transit_qty), 2),
            "net_available_stock": round(net_available, 2),
            "forecast_daily_demand": round(avg_daily, 3),
            "forecast_horizon_demand": round(float(forecast["predicted_demand"]), 2),
            "eoq": round(eoq, 2),
            "safety_stock": round(ss, 2),
            "reorder_point": round(rop, 2),
            "recommended_order_quantity": rec_qty,
            "reorder_triggered": net_available <= rop,
            "stockout_risk_score": risk_prob,
            "stockout_risk_level": risk_level.lower(),
            "synthetic_data_used": synthetic_used,
            "historical_data_used": True,
            "missing_fields": missing_fields,
            "stock_source_note": (
                "Synthetic stock assumption (M5 does not contain live warehouse stock)."
                if synthetic_used
                else "Caller-provided operational stock level."
            ),
        }


@lru_cache(maxsize=1)
def get_inventory_adapter() -> InventoryAdapter:
    return InventoryAdapter()
