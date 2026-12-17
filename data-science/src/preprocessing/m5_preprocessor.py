"""Memory-efficient M5 preprocessing: wide-to-long melt, validated joins, and Parquet export."""

from __future__ import annotations

import gc
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.common.config import DEFAULT_PATHS
from src.common.utils import get_logger

logger = get_logger(__name__)


def _prepare_calendar(calendar_path: Path) -> pd.DataFrame:
    cal = pd.read_csv(calendar_path)
    if not cal["d"].is_unique:
        raise ValueError("calendar.csv contains duplicate 'd' keys.")
    cal["date"] = pd.to_datetime(cal["date"])
    cal["day_idx"] = cal["d"].str.replace("d_", "", regex=False).astype("int16")
    cal["wm_yr_wk"] = cal["wm_yr_wk"].astype("int16")
    cal["wday"] = cal["wday"].astype("int8")
    cal["month"] = cal["month"].astype("int8")
    cal["year"] = cal["year"].astype("int16")
    for col in ("snap_CA", "snap_TX", "snap_WI"):
        cal[col] = cal[col].astype("int8")
    cal["has_event"] = (
        cal["event_name_1"].notna() | cal["event_name_2"].notna()
    ).astype("int8")
    cal["event_name_1"] = cal["event_name_1"].fillna("None").astype("string")
    cal["event_type_1"] = cal["event_type_1"].fillna("None").astype("string")
    cal["event_name_2"] = cal["event_name_2"].fillna("None").astype("string")
    cal["event_type_2"] = cal["event_type_2"].fillna("None").astype("string")
    return cal


def _prepare_prices(prices_path: Path) -> pd.DataFrame:
    prices = pd.read_csv(
        prices_path,
        dtype={
            "store_id": "string",
            "item_id": "string",
            "wm_yr_wk": "int16",
            "sell_price": "float32",
        },
    )
    dup_count = int(prices.duplicated(subset=["store_id", "item_id", "wm_yr_wk"]).sum())
    if dup_count > 0:
        raise ValueError(f"sell_prices.csv contains {dup_count} duplicate keys.")
    return prices


def _melt_and_merge_store(
    store_df: pd.DataFrame,
    day_cols: list[str],
    cal_df: pd.DataFrame,
    store_prices: pd.DataFrame,
) -> pd.DataFrame:
    """Convert one store's wide sales table to long format and validate all joins."""
    id_cols = ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id"]
    long_df = store_df.melt(
        id_vars=id_cols,
        value_vars=day_cols,
        var_name="d",
        value_name="sales",
    )
    long_df["sales"] = long_df["sales"].astype("int16")
    expected_rows = len(long_df)

    # Merge calendar on day key 'd'
    long_df = long_df.merge(cal_df, on="d", how="left", validate="many_to_one")
    if len(long_df) != expected_rows:
        raise ValueError(
            f"Calendar join changed row count from {expected_rows} to {len(long_df)}."
        )
    if long_df["date"].isna().any():
        raise ValueError("Calendar join produced missing dates.")

    # Merge prices on store_id, item_id, wm_yr_wk
    long_df = long_df.merge(
        store_prices,
        on=["store_id", "item_id", "wm_yr_wk"],
        how="left",
        validate="many_to_one",
    )
    if len(long_df) != expected_rows:
        raise ValueError(
            f"Price join changed row count from {expected_rows} to {len(long_df)}."
        )

    # Flag pre-launch / unavailable prices explicitly instead of leaking future prices
    long_df["price_missing"] = long_df["sell_price"].isna().astype("int8")

    # Compute state-aligned SNAP indicator for each store's state
    state_val = str(long_df["state_id"].iloc[0])
    snap_col = f"snap_{state_val}"
    long_df["snap"] = long_df[snap_col].astype("int8")

    return long_df


def preprocess_m5(
    m5_dir: Path | None = None,
    output_dir: Path | None = None,
    use_evaluation_file: bool = True,
    recent_panel_days: int = 420,
    max_items_per_store_panel: int | None = None,
    write_full_partitioned: bool = True,
) -> dict[str, Any]:
    """Run full memory-efficient M5 preprocessing and save processed Parquet artifacts."""
    m5_path = m5_dir or DEFAULT_PATHS.m5_dir
    out_path = output_dir or DEFAULT_PATHS.processed_dir
    out_path.mkdir(parents=True, exist_ok=True)

    sales_filename = (
        "sales_train_evaluation.csv"
        if use_evaluation_file and (m5_path / "sales_train_evaluation.csv").exists()
        else "sales_train_validation.csv"
    )
    sales_path = m5_path / sales_filename
    logger.info("Preprocessing M5 using %s", sales_path)

    cal_df = _prepare_calendar(m5_path / "calendar.csv")
    prices_df = _prepare_prices(m5_path / "sell_prices.csv")

    header = pd.read_csv(sales_path, nrows=0).columns.tolist()
    id_cols = ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id"]
    day_cols = [c for c in header if c.startswith("d_")]
    dtype_map: dict[str, str] = {c: "string" for c in id_cols}
    dtype_map.update({c: "int16" for c in day_cols})

    sales_wide = pd.read_csv(sales_path, dtype=dtype_map)
    if sales_wide["id"].duplicated().any():
        raise ValueError("Duplicate series IDs detected in M5 sales file.")

    max_day_idx = int(cal_df.loc[cal_df["d"].isin(day_cols), "day_idx"].max())
    recent_min_day = max(1, max_day_idx - recent_panel_days + 1)

    partitioned_dir = out_path / "m5_long_partitioned"
    if write_full_partitioned:
        partitioned_dir.mkdir(parents=True, exist_ok=True)

    daily_agg_chunks: list[pd.DataFrame] = []
    item_summary_chunks: list[pd.DataFrame] = []
    recent_panel_chunks: list[pd.DataFrame] = []

    total_long_rows = 0
    total_missing_prices = 0
    stores = sorted(sales_wide["store_id"].unique().tolist())

    for store_id in stores:
        store_wide = sales_wide[sales_wide["store_id"] == store_id].copy()
        store_prices = prices_df[prices_df["store_id"] == store_id].copy()
        store_long = _melt_and_merge_store(store_wide, day_cols, cal_df, store_prices)

        total_long_rows += len(store_long)
        total_missing_prices += int(store_long["price_missing"].sum())

        if write_full_partitioned:
            store_out_dir = partitioned_dir / f"store_id={store_id}"
            store_out_dir.mkdir(parents=True, exist_ok=True)
            store_long.to_parquet(store_out_dir / "part-0.parquet", index=False)

        # Vectorized indicator columns for fast C-level groupby aggregations
        store_long["_is_active"] = (store_long["price_missing"] == 0).astype("int8")
        store_long["_is_zero_sale"] = (store_long["sales"] == 0).astype("int8")

        # Daily aggregated summary (preserving exact totals across all days)
        agg = (
            store_long.groupby(
                [
                    "date",
                    "d",
                    "day_idx",
                    "wday",
                    "weekday",
                    "month",
                    "year",
                    "wm_yr_wk",
                    "has_event",
                    "event_name_1",
                    "event_type_1",
                    "snap",
                    "state_id",
                    "store_id",
                    "cat_id",
                    "dept_id",
                ],
                observed=True,
                as_index=False,
            )
            .agg(
                total_sales=("sales", "sum"),
                active_items=("_is_active", "sum"),
                zero_sales_count=("_is_zero_sale", "sum"),
                total_series=("sales", "count"),
                mean_sell_price=("sell_price", "mean"),
            )
        )
        daily_agg_chunks.append(agg)

        # Item-store summary across full horizon
        item_sum = (
            store_long.groupby(
                ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id"],
                observed=True,
                as_index=False,
            )
            .agg(
                total_sales=("sales", "sum"),
                mean_daily_sales=("sales", "mean"),
                zero_sales_days=("_is_zero_sale", "sum"),
                total_days=("sales", "count"),
                active_days=("_is_active", "sum"),
                mean_sell_price=("sell_price", "mean"),
            )
        )
        item_sum["zero_sales_rate"] = item_sum["zero_sales_days"] / item_sum["total_days"]
        item_summary_chunks.append(item_sum)

        store_long.drop(columns=["_is_active", "_is_zero_sale"], inplace=True)

        # Recent panel for fast ML training (active rows + trailing window)
        recent = store_long[store_long["day_idx"] >= recent_min_day].copy()
        if max_items_per_store_panel is not None:
            top_items = (
                item_sum.sort_values("total_sales", ascending=False)
                .head(max_items_per_store_panel)["item_id"]
                .tolist()
            )
            recent = recent[recent["item_id"].isin(top_items)].copy()
        recent_panel_chunks.append(recent)

        logger.info(
            "Processed store=%s | long_rows=%d | missing_prices=%d",
            store_id,
            len(store_long),
            int(store_long["price_missing"].sum()),
        )
        del store_wide, store_prices, store_long
        gc.collect()

    daily_agg_df = pd.concat(daily_agg_chunks, ignore_index=True)
    item_summary_df = pd.concat(item_summary_chunks, ignore_index=True)
    recent_panel_df = pd.concat(recent_panel_chunks, ignore_index=True)

    daily_agg_path = out_path / "m5_eda_daily_agg.parquet"
    item_summary_path = out_path / "m5_item_store_summary.parquet"
    recent_panel_path = out_path / "m5_recent_panel.parquet"

    daily_agg_df.to_parquet(daily_agg_path, index=False)
    item_summary_df.to_parquet(item_summary_path, index=False)
    recent_panel_df.to_parquet(recent_panel_path, index=False)

    summary = {
        "source_sales_file": sales_filename,
        "num_stores": len(stores),
        "num_day_columns": len(day_cols),
        "total_long_rows": int(total_long_rows),
        "total_missing_prices": int(total_missing_prices),
        "missing_price_fraction": round(total_missing_prices / max(total_long_rows, 1), 4),
        "recent_panel_min_day": int(recent_min_day),
        "recent_panel_max_day": int(max_day_idx),
        "recent_panel_rows": int(len(recent_panel_df)),
        "outputs": {
            "partitioned_long_dir": str(partitioned_dir) if write_full_partitioned else None,
            "daily_agg_parquet": str(daily_agg_path),
            "item_summary_parquet": str(item_summary_path),
            "recent_panel_parquet": str(recent_panel_path),
        },
    }
    meta_path = out_path / "m5_preprocessing_summary.json"
    meta_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    logger.info("Saved M5 preprocessing summary to %s", meta_path)
    return summary


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    summary = preprocess_m5()
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
