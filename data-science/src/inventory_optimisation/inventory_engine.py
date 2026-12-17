"""Inventory optimisation engine combining M5 demand statistics/forecasts with synthetic stock levels."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm

from src.common.config import DEFAULT_PATHS, DEFAULT_RANDOM_SEED
from src.common.schemas import InventoryRecommendation
from src.common.utils import get_logger

logger = get_logger(__name__)


def compute_eoq(
    annual_demand: float,
    ordering_cost: float = 50.0,
    unit_cost: float = 5.0,
    holding_rate: float = 0.20,
) -> float:
    """Compute Economic Order Quantity: sqrt(2 * D * S / H)."""
    if annual_demand <= 0 or ordering_cost <= 0 or unit_cost <= 0 or holding_rate <= 0:
        return 0.0
    holding_cost = unit_cost * holding_rate
    return float(np.sqrt((2.0 * annual_demand * ordering_cost) / holding_cost))


def compute_safety_stock(
    avg_daily_demand: float,
    demand_std: float,
    lead_time_days: float = 5.0,
    lead_time_std_days: float = 1.0,
    service_level: float = 0.95,
) -> float:
    """Compute safety stock accounting for both demand and lead-time uncertainty."""
    if avg_daily_demand <= 0 or lead_time_days <= 0:
        return 0.0
    z = float(norm.ppf(np.clip(service_level, 0.5, 0.999)))
    variance = (lead_time_days * (demand_std ** 2)) + ((avg_daily_demand ** 2) * (lead_time_std_days ** 2))
    return float(z * np.sqrt(max(variance, 0.0)))


def compute_reorder_point(
    avg_daily_demand: float,
    lead_time_days: float,
    safety_stock: float,
) -> float:
    """ROP = Average Daily Demand * Lead Time + Safety Stock."""
    return float(max(0.0, avg_daily_demand * lead_time_days + safety_stock))


def estimate_stockout_risk(
    current_stock: float,
    avg_daily_demand: float,
    demand_std: float,
    lead_time_days: float = 5.0,
    lead_time_std_days: float = 1.0,
) -> tuple[float, str]:
    """Estimate probability of stocking out during replenishment lead time."""
    if avg_daily_demand <= 0:
        return 0.0, "LOW"
    mu_l = avg_daily_demand * lead_time_days
    sigma_l = float(
        np.sqrt(
            max(
                (lead_time_days * (demand_std ** 2))
                + ((avg_daily_demand ** 2) * (lead_time_std_days ** 2)),
                1e-6,
            )
        )
    )
    prob = float(1.0 - norm.cdf((current_stock - mu_l) / sigma_l))
    prob = float(np.clip(prob, 0.0, 1.0))
    if prob >= 0.30:
        tier = "HIGH"
    elif prob >= 0.10:
        tier = "MEDIUM"
    else:
        tier = "LOW"
    return round(prob, 4), tier


def assign_abc_xyz(df: pd.DataFrame) -> pd.DataFrame:
    """Assign ABC (revenue Pareto) and XYZ (demand CV) classes."""
    out = df.copy()
    out["annual_value"] = out["annual_demand"] * out["unit_price"]
    out = out.sort_values("annual_value", ascending=False).reset_index(drop=True)
    total_val = float(out["annual_value"].sum())
    if total_val > 0:
        cum_share = out["annual_value"].cumsum() / total_val
        prev_cum_share = cum_share.shift(1, fill_value=0.0)
    else:
        prev_cum_share = pd.Series(np.ones(len(out)), index=out.index)

    out["abc_class"] = np.where(
        prev_cum_share < 0.80,
        "A",
        np.where(prev_cum_share < 0.95, "B", "C"),
    )

    cv = np.where(
        out["avg_daily_demand"] > 0,
        out["demand_std"] / out["avg_daily_demand"],
        999.0,
    )
    out["demand_cv"] = np.round(cv, 4)
    out["xyz_class"] = np.where(cv <= 0.5, "X", np.where(cv <= 1.0, "Y", "Z"))
    return out


def generate_synthetic_inventory_table(
    item_summary: pd.DataFrame,
    sample_n: int = 500,
    seed: int = DEFAULT_RANDOM_SEED,
    output_path: Path | None = None,
) -> pd.DataFrame:
    """Create a clearly labelled synthetic warehouse stock dataset (M5 lacks live stock)."""
    rng = np.random.default_rng(seed)
    active = (
        item_summary[item_summary["mean_daily_sales"] > 0]
        .sort_values("total_sales", ascending=False)
        .head(sample_n)
        .copy()
    )
    # Simulate realistic days-of-supply between 1 and 22 days
    days_of_cover = rng.uniform(1.0, 22.0, size=len(active))
    active["synthetic_stock_on_hand"] = np.round(
        active["mean_daily_sales"] * days_of_cover, 0
    ).astype(int)
    active["assumed_lead_time_days"] = np.round(
        rng.uniform(3.0, 8.0, size=len(active)), 1
    )
    active["assumed_lead_time_std_days"] = np.round(
        rng.uniform(0.5, 2.0, size=len(active)), 2
    )
    active["assumed_ordering_cost"] = 50.0
    active["assumed_holding_rate"] = 0.20
    active["is_synthetic_stock"] = True
    active["synthetic_note"] = (
        "Synthetic stock level generated for controlled inventory optimisation; "
        "M5 dataset contains historical retail sales only."
    )

    cols = [
        "id",
        "item_id",
        "store_id",
        "cat_id",
        "dept_id",
        "mean_daily_sales",
        "mean_sell_price",
        "synthetic_stock_on_hand",
        "assumed_lead_time_days",
        "assumed_lead_time_std_days",
        "assumed_ordering_cost",
        "assumed_holding_rate",
        "is_synthetic_stock",
        "synthetic_note",
    ]
    out_df = active[cols].copy()
    save_path = output_path or (DEFAULT_PATHS.synthetic_dir / "synthetic_inventory_levels.csv")
    save_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(save_path, index=False)
    logger.info("Saved synthetic inventory table (%d rows) to %s", len(out_df), save_path)
    return out_df


def run_inventory_optimisation(
    horizon_days: int = 28,
    service_level: float = 0.95,
    processed_dir: Path | None = None,
    synthetic_dir: Path | None = None,
) -> pd.DataFrame:
    """Run EOQ, Safety Stock, ROP, ABC/XYZ, and stockout risk over M5 + synthetic inventory."""
    proc_path = processed_dir or DEFAULT_PATHS.processed_dir
    syn_path = synthetic_dir or DEFAULT_PATHS.synthetic_dir

    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    item_summary = pd.read_parquet(proc_path / "m5_item_store_summary.parquet")
    syn_df = generate_synthetic_inventory_table(
        item_summary=item_summary,
        sample_n=500,
        output_path=syn_path / "synthetic_inventory_levels.csv",
    )

    # Filter in PyArrow C++ before Pandas conversion to avoid loading 12.8M rows
    table = pq.read_table(
        proc_path / "m5_recent_panel.parquet",
        columns=["id", "sales", "sell_price"],
    )
    mask = pc.is_in(table["id"], value_set=pa.array(syn_df["id"].astype(str).tolist()))
    recent_sub = table.filter(mask).to_pandas()
    del table
    demand_stats = (
        recent_sub.groupby("id", observed=True, as_index=False)
        .agg(
            avg_daily_demand=("sales", "mean"),
            demand_std=("sales", "std"),
            unit_price=("sell_price", "median"),
        )
    )
    demand_stats["demand_std"] = demand_stats["demand_std"].fillna(0.0)
    demand_stats["unit_price"] = demand_stats["unit_price"].fillna(5.0).clip(lower=0.25)

    merged = syn_df.merge(demand_stats, on="id", how="inner")
    merged["annual_demand"] = merged["avg_daily_demand"] * 365.0
    merged = assign_abc_xyz(merged)

    records: list[dict[str, Any]] = []
    for _, row in merged.iterrows():
        avg_d = float(row["avg_daily_demand"])
        std_d = float(row["demand_std"])
        lt = float(row["assumed_lead_time_days"])
        lt_std = float(row["assumed_lead_time_std_days"])
        stock = float(row["synthetic_stock_on_hand"])
        unit_cost = float(row["unit_price"]) * 0.65  # assumed wholesale cost margin

        eoq = compute_eoq(
            annual_demand=float(row["annual_demand"]),
            ordering_cost=float(row["assumed_ordering_cost"]),
            unit_cost=unit_cost,
            holding_rate=float(row["assumed_holding_rate"]),
        )
        ss = compute_safety_stock(
            avg_daily_demand=avg_d,
            demand_std=std_d,
            lead_time_days=lt,
            lead_time_std_days=lt_std,
            service_level=service_level,
        )
        rop = compute_reorder_point(avg_d, lt, ss)
        rec_qty = max(0.0, eoq) if stock <= rop else 0.0
        risk_prob, risk_level = estimate_stockout_risk(
            current_stock=stock,
            avg_daily_demand=avg_d,
            demand_std=std_d,
            lead_time_days=lt,
            lead_time_std_days=lt_std,
        )

        rec = InventoryRecommendation(
            product_id=str(row["item_id"]),
            store_id=str(row["store_id"]),
            current_stock_assumption=round(stock, 2),
            forecast_daily_demand=round(avg_d, 3),
            forecast_horizon_demand=round(avg_d * horizon_days, 2),
            eoq=round(eoq, 2),
            safety_stock=round(ss, 2),
            reorder_point=round(rop, 2),
            recommended_order_quantity=round(rec_qty, 2),
            abc_class=str(row["abc_class"]),
            xyz_class=str(row["xyz_class"]),
            stockout_risk_score=risk_prob,
            stockout_risk_level=risk_level,
            is_synthetic_stock=True,
        )
        d = rec.model_dump()
        d["demand_cv"] = float(row["demand_cv"])
        records.append(d)

    res_df = pd.DataFrame(records)
    out_csv = syn_path / "inventory_recommendations.csv"
    res_df.to_csv(out_csv, index=False)

    summary = {
        "items_optimised": int(len(res_df)),
        "abc_counts": {str(k): int(v) for k, v in res_df["abc_class"].value_counts().items()},
        "xyz_counts": {str(k): int(v) for k, v in res_df["xyz_class"].value_counts().items()},
        "stockout_risk_counts": {
            str(k): int(v) for k, v in res_df["stockout_risk_level"].value_counts().items()
        },
        "items_needing_reorder": int((res_df["recommended_order_quantity"] > 0).sum()),
        "synthetic_stock_warning": (
            "Current stock levels and wholesale/ordering cost parameters are synthetic "
            "assumptions combined with real M5 historical sales statistics."
        ),
    }
    (DEFAULT_PATHS.docs_dir / "inventory_optimisation_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    logger.info("Inventory optimisation complete: %s", summary)
    return res_df


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    df = run_inventory_optimisation()
    print(df.head(5).to_string(index=False))


if __name__ == "__main__":
    main()
