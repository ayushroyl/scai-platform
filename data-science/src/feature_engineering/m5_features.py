"""Leak-free time-series feature engineering for M5 demand forecasting."""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURE_COLUMNS = [
    "day_of_week",
    "day_of_month",
    "month",
    "year",
    "is_weekend",
    "is_holiday",
    "snap",
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    "rolling_mean_7",
    "rolling_mean_14",
    "rolling_mean_28",
    "rolling_std_7",
    "rolling_std_28",
    "sell_price",
    "price_change",
    "store_code",
    "cat_code",
    "dept_code",
    "state_code",
    "item_code",
]


def encode_categorical_codes(
    df: pd.DataFrame,
    category_maps: dict[str, dict[str, int]] | None = None,
) -> tuple[pd.DataFrame, dict[str, dict[str, int]]]:
    """Map categorical IDs to stable integer codes with -1 fallback for unseen values."""
    out = df.copy()
    col_pairs = [
        ("store_id", "store_code"),
        ("cat_id", "cat_code"),
        ("dept_id", "dept_code"),
        ("state_id", "state_code"),
        ("item_id", "item_code"),
    ]
    maps: dict[str, dict[str, int]] = {} if category_maps is None else category_maps

    for raw_col, code_col in col_pairs:
        if category_maps is None:
            uniques = sorted(out[raw_col].astype(str).unique().tolist())
            maps[raw_col] = {val: idx for idx, val in enumerate(uniques)}
        mapping = maps[raw_col]
        out[code_col] = out[raw_col].astype(str).map(mapping).fillna(-1).astype("int32")

    return out, maps


def build_m5_features(
    df: pd.DataFrame,
    category_maps: dict[str, dict[str, int]] | None = None,
    drop_na_lags: bool = True,
) -> tuple[pd.DataFrame, dict[str, dict[str, int]]]:
    """Construct strictly causal (non-leaking) calendar, price, lag, and rolling features.

    Every lag and rolling statistic uses shifted historical sales (`sales.shift(1)`)
    so that target values at day `t` or `t + k` never enter day `t` features.
    """
    required_cols = {"item_id", "store_id", "date", "sales", "sell_price"}
    missing = required_cols - set(df.columns)
    if missing:
        raise ValueError(f"Input dataframe missing required columns: {sorted(missing)}")
    if df.empty:
        raise ValueError("Cannot build features on an empty dataframe.")

    work = df.copy()
    work["date"] = pd.to_datetime(work["date"])
    sort_col = "day_idx" if "day_idx" in work.columns else "date"
    work = work.sort_values(["store_id", "item_id", sort_col]).reset_index(drop=True)

    # Calendar features
    work["day_of_week"] = work["date"].dt.dayofweek.astype("int8")
    work["day_of_month"] = work["date"].dt.day.astype("int8")
    work["month"] = work["date"].dt.month.astype("int8")
    work["year"] = work["date"].dt.year.astype("int16")
    work["is_weekend"] = (work["day_of_week"] >= 5).astype("int8")

    if "has_event" in work.columns:
        work["is_holiday"] = work["has_event"].astype("int8")
    elif "event_name_1" in work.columns:
        work["is_holiday"] = (
            work["event_name_1"].notna() & (work["event_name_1"].astype(str) != "None")
        ).astype("int8")
    else:
        work["is_holiday"] = np.int8(0)

    if "snap" not in work.columns:
        work["snap"] = np.int8(0)
    else:
        work["snap"] = work["snap"].astype("int8")

    grp = work.groupby(["store_id", "item_id"], observed=True, sort=False)

    # Forward-fill past price only (never backfill from future)
    work["sell_price"] = grp["sell_price"].ffill().astype("float32")
    prev_price = grp["sell_price"].shift(1)
    work["price_change"] = (work["sell_price"] - prev_price).fillna(0.0).astype("float32")

    # Strictly causal lags
    for lag in (1, 7, 14, 28):
        work[f"lag_{lag}"] = grp["sales"].shift(lag).astype("float32")

    # Strictly causal rolling stats computed on lag_1 (t-1 backwards)
    shifted_sales = grp["sales"].shift(1)
    shifted_grp = shifted_sales.groupby([work["store_id"], work["item_id"]], observed=True, sort=False)
    for win in (7, 14, 28):
        work[f"rolling_mean_{win}"] = (
            shifted_grp.rolling(win, min_periods=win)
            .mean()
            .reset_index(level=[0, 1], drop=True)
            .astype("float32")
        )
    for win in (7, 28):
        work[f"rolling_std_{win}"] = (
            shifted_grp.rolling(win, min_periods=win)
            .std()
            .fillna(0.0)
            .reset_index(level=[0, 1], drop=True)
            .astype("float32")
        )

    work, resolved_maps = encode_categorical_codes(work, category_maps=category_maps)

    if drop_na_lags:
        work = work.dropna(
            subset=["sell_price", "lag_28", "rolling_mean_28"]
        ).reset_index(drop=True)

    return work, resolved_maps
