"""Memory-efficient inspection of the M5 Forecasting dataset."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.common.config import DEFAULT_PATHS
from src.common.utils import get_logger

logger = get_logger(__name__)

M5_REQUIRED_FILES = [
    "calendar.csv",
    "sell_prices.csv",
    "sales_train_validation.csv",
]
M5_OPTIONAL_FILES = [
    "sales_train_evaluation.csv",
    "sample_submission.csv",
]


def inspect_m5_datasets(m5_dir: Path | None = None) -> dict[str, Any]:
    """Inspect all available M5 CSV files and return structured summary statistics."""
    m5_path = m5_dir or DEFAULT_PATHS.m5_dir
    if not m5_path.exists():
        raise FileNotFoundError(
            f"M5 dataset directory not found at '{m5_path}'. "
            "Expected calendar.csv, sell_prices.csv, and sales_train_validation.csv."
        )

    missing_required = [f for f in M5_REQUIRED_FILES if not (m5_path / f).exists()]
    if missing_required:
        raise FileNotFoundError(
            f"Missing required M5 file(s) in '{m5_path}': {missing_required}"
        )

    report: dict[str, Any] = {
        "m5_dir": str(m5_path),
        "available_files": sorted([p.name for p in m5_path.glob("*.csv")]),
        "tables": {},
    }

    # 1. Calendar
    calendar_df = pd.read_csv(m5_path / "calendar.csv")
    report["tables"]["calendar.csv"] = {
        "shape": list(calendar_df.shape),
        "columns": list(calendar_df.columns),
        "dtypes": {col: str(dt) for col, dt in calendar_df.dtypes.items()},
        "missing_values": {col: int(v) for col, v in calendar_df.isna().sum().items() if v > 0},
        "duplicate_rows": int(calendar_df.duplicated().sum()),
        "date_range": [str(calendar_df["date"].min()), str(calendar_df["date"].max())],
        "unique_events_1": int(calendar_df["event_name_1"].nunique(dropna=True)),
        "unique_events_2": int(calendar_df["event_name_2"].nunique(dropna=True)),
    }

    # 2. Sell prices
    prices_df = pd.read_csv(
        m5_path / "sell_prices.csv",
        dtype={
            "store_id": "category",
            "item_id": "category",
            "wm_yr_wk": "int32",
            "sell_price": "float32",
        },
    )
    report["tables"]["sell_prices.csv"] = {
        "shape": list(prices_df.shape),
        "columns": list(prices_df.columns),
        "dtypes": {col: str(dt) for col, dt in prices_df.dtypes.items()},
        "missing_values": {col: int(v) for col, v in prices_df.isna().sum().items() if v > 0},
        "duplicate_keys": int(prices_df.duplicated(subset=["store_id", "item_id", "wm_yr_wk"]).sum()),
        "price_summary": {
            "min": float(prices_df["sell_price"].min()),
            "median": float(prices_df["sell_price"].median()),
            "mean": float(prices_df["sell_price"].mean()),
            "max": float(prices_df["sell_price"].max()),
        },
        "unique_stores": int(prices_df["store_id"].nunique()),
        "unique_items": int(prices_df["item_id"].nunique()),
    }
    del prices_df

    # 3. Sales files (validation and evaluation if available)
    sales_files = ["sales_train_validation.csv"]
    if (m5_path / "sales_train_evaluation.csv").exists():
        sales_files.append("sales_train_evaluation.csv")

    for fname in sales_files:
        # Read metadata columns first, then downcast day columns to int16
        header = pd.read_csv(m5_path / fname, nrows=0).columns.tolist()
        id_cols = ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id"]
        day_cols = [c for c in header if c.startswith("d_")]
        dtype_map = {c: "category" for c in id_cols if c != "id"}
        dtype_map["id"] = "string"
        dtype_map.update({c: "int16" for c in day_cols})

        df = pd.read_csv(m5_path / fname, dtype=dtype_map)
        sales_matrix = df[day_cols].to_numpy(dtype=np.int16)
        zero_mask = sales_matrix == 0

        cat_zero_rates: dict[str, float] = {}
        for cat_id, grp_idx in df.groupby("cat_id", observed=True).groups.items():
            sub_mat = sales_matrix[list(grp_idx)]
            cat_zero_rates[str(cat_id)] = round(float((sub_mat == 0).mean()), 4)

        report["tables"][fname] = {
            "shape": list(df.shape),
            "id_columns": id_cols,
            "num_day_columns": len(day_cols),
            "first_day": day_cols[0],
            "last_day": day_cols[-1],
            "missing_values_total": int(df.isna().sum().sum()),
            "duplicate_ids": int(df["id"].duplicated().sum()),
            "duplicate_item_store_pairs": int(df.duplicated(subset=["item_id", "store_id"]).sum()),
            "unique_items": int(df["item_id"].nunique()),
            "unique_stores": int(df["store_id"].nunique()),
            "unique_departments": int(df["dept_id"].nunique()),
            "unique_categories": int(df["cat_id"].nunique()),
            "unique_states": int(df["state_id"].nunique()),
            "product_store_combinations": int(len(df)),
            "categories": sorted([str(x) for x in df["cat_id"].unique()]),
            "departments": sorted([str(x) for x in df["dept_id"].unique()]),
            "stores": sorted([str(x) for x in df["store_id"].unique()]),
            "states": sorted([str(x) for x in df["state_id"].unique()]),
            "daily_sales_distribution": {
                "min": int(sales_matrix.min()),
                "p25": float(np.percentile(sales_matrix, 25)),
                "median": float(np.median(sales_matrix)),
                "mean": round(float(sales_matrix.mean()), 4),
                "p75": float(np.percentile(sales_matrix, 75)),
                "p95": float(np.percentile(sales_matrix, 95)),
                "p99": float(np.percentile(sales_matrix, 99)),
                "max": int(sales_matrix.max()),
                "total_units_sold": int(sales_matrix.sum()),
            },
            "zero_sales_fraction": round(float(zero_mask.mean()), 4),
            "zero_sales_fraction_by_category": cat_zero_rates,
        }
        del df, sales_matrix

    return report


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    report = inspect_m5_datasets()
    out_path = DEFAULT_PATHS.docs_dir / "m5_inspection_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Saved M5 inspection report to %s", out_path)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
