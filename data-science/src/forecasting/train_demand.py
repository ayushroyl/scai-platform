"""Train and evaluate baseline, Random Forest, and XGBoost demand forecasting models."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from xgboost import XGBRegressor

from evaluation.forecasting_metrics import evaluate_forecast_predictions
from evaluation.model_comparison import save_model_comparison
from src.common.config import DEFAULT_PATHS, DEFAULT_RANDOM_SEED
from src.common.utils import get_logger, set_global_seed
from src.feature_engineering.m5_features import FEATURE_COLUMNS, build_m5_features

logger = get_logger(__name__)

MODEL_PROFILES = {
    "Naive": {
        "strengths": "Zero training cost, strong short-term anchor for stable SKUs.",
        "weaknesses": "Ignores weekly seasonality, trends, prices, and holidays.",
    },
    "SeasonalNaive7": {
        "strengths": "Captures weekly retail shopping cycles with zero parameters.",
        "weaknesses": "Cannot adapt to price changes, holidays, or recent level shifts.",
    },
    "MovingAverage28": {
        "strengths": "Smooths daily noise and reduces variance on intermittent items.",
        "weaknesses": "Lags behind sudden demand changes and ignores calendar events.",
    },
    "RandomForest": {
        "strengths": "Handles non-linear interactions and requires minimal scaling.",
        "weaknesses": "Larger serialized size and slower inference than gradient boosting.",
    },
    "XGBoost": {
        "strengths": "High accuracy on tabular lag/calendar features, fast histogram training.",
        "weaknesses": "Sensitive to hyperparameters and requires careful lag construction.",
    },
}


def _select_stratified_series(
    item_summary: pd.DataFrame,
    n_series: int = 3000,
    seed: int = DEFAULT_RANDOM_SEED,
) -> list[str]:
    """Select a stratified set of series across all stores and departments."""
    if n_series >= len(item_summary):
        return item_summary["id"].astype(str).tolist()

    rng = np.random.default_rng(seed)
    active = item_summary[item_summary["active_days"] >= 60].copy()
    groups = active.groupby(["store_id", "dept_id"], observed=True)
    per_group = max(1, n_series // max(len(groups), 1))

    selected: list[str] = []
    for _, grp in groups:
        # Take top half by volume + random half to capture both fast and slow movers
        grp_sorted = grp.sort_values("total_sales", ascending=False)
        n_take = min(per_group, len(grp_sorted))
        n_top = max(1, n_take // 2)
        top_ids = grp_sorted.head(n_top)["id"].astype(str).tolist()
        rem = grp_sorted.iloc[n_top:]["id"].astype(str).tolist()
        n_rand = min(n_take - len(top_ids), len(rem))
        rand_ids = rng.choice(rem, size=n_rand, replace=False).tolist() if n_rand > 0 else []
        selected.extend(top_ids + rand_ids)

    return selected[:n_series]


def _recursive_ml_forecast(
    model: Any,
    history_df: pd.DataFrame,
    future_calendar_df: pd.DataFrame,
    category_maps: dict[str, dict[str, int]],
) -> pd.DataFrame:
    """Perform leak-free recursive multi-step forecasting day by day over future_calendar_df."""
    hist = history_df.sort_values(["id", "day_idx"]).copy()
    future_days = sorted(future_calendar_df["day_idx"].unique().tolist())

    # Maintain rolling sales buffer of last 30 days per series
    tail_hist = hist.groupby("id", observed=True, sort=False).tail(30).copy()
    series_meta = (
        tail_hist[
            ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id", "sell_price"]
        ]
        .drop_duplicates(subset=["id"], keep="last")
        .reset_index(drop=True)
    )

    # Pre-build numpy sales buffer dictionary: id -> list of last 28 sales
    sales_buffers: dict[str, list[float]] = {
        str(sid): grp["sales"].astype(float).tolist()[-28:]
        for sid, grp in tail_hist.groupby("id", observed=True, sort=False)
    }

    last_prices = series_meta.set_index("id")["sell_price"].to_dict()
    from src.feature_engineering.m5_features import encode_categorical_codes

    series_meta_enc, _ = encode_categorical_codes(series_meta, category_maps=category_maps)

    preds_all: list[pd.DataFrame] = []
    for day_idx in future_days:
        cal_row = future_calendar_df[future_calendar_df["day_idx"] == day_idx].iloc[0]
        step_df = series_meta_enc.copy()
        step_df["day_idx"] = int(day_idx)
        step_df["d"] = str(cal_row["d"])
        step_df["date"] = pd.to_datetime(cal_row["date"])
        step_df["day_of_week"] = int(step_df["date"].dt.dayofweek.iloc[0])
        step_df["day_of_month"] = int(step_df["date"].dt.day.iloc[0])
        step_df["month"] = int(step_df["date"].dt.month.iloc[0])
        step_df["year"] = int(step_df["date"].dt.year.iloc[0])
        step_df["is_weekend"] = int(step_df["day_of_week"].iloc[0] >= 5)
        step_df["is_holiday"] = int(cal_row["has_event"])
        step_df["snap"] = step_df["state_id"].map(
            {
                "CA": int(cal_row["snap_CA"]),
                "TX": int(cal_row["snap_TX"]),
                "WI": int(cal_row["snap_WI"]),
            }
        ).astype("int8")

        # Update price if known in future_calendar_df, else carry forward last known price
        if "sell_price_map" in cal_row and isinstance(cal_row["sell_price_map"], dict):
            pass
        step_df["sell_price"] = step_df["id"].map(last_prices).astype("float32")
        step_df["price_change"] = np.float32(0.0)

        # Build lag & rolling features strictly from sales_buffers
        sids = step_df["id"].astype(str).tolist()
        buf_mat = np.array([sales_buffers[s][-28:] for s in sids], dtype=np.float32)

        step_df["lag_1"] = buf_mat[:, -1]
        step_df["lag_7"] = buf_mat[:, -7]
        step_df["lag_14"] = buf_mat[:, -14]
        step_df["lag_28"] = buf_mat[:, -28]
        step_df["rolling_mean_7"] = buf_mat[:, -7:].mean(axis=1)
        step_df["rolling_mean_14"] = buf_mat[:, -14:].mean(axis=1)
        step_df["rolling_mean_28"] = buf_mat.mean(axis=1)
        step_df["rolling_std_7"] = buf_mat[:, -7:].std(axis=1, ddof=1)
        step_df["rolling_std_28"] = buf_mat.std(axis=1, ddof=1)

        y_hat = np.clip(model.predict(step_df[FEATURE_COLUMNS]), 0.0, None)
        step_df["y_pred"] = y_hat.astype("float32")

        for sid, pred_val in zip(sids, y_hat):
            sales_buffers[sid].append(float(pred_val))
            if len(sales_buffers[sid]) > 28:
                sales_buffers[sid].pop(0)

        preds_all.append(
            step_df[["id", "item_id", "store_id", "date", "day_idx", "d", "y_pred"]]
        )

    return pd.concat(preds_all, ignore_index=True)


def _baseline_forecasts(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
) -> dict[str, tuple[pd.DataFrame, float]]:
    """Compute fixed-origin Naive, Seasonal Naive (7d), and 28-day Moving Average baselines."""
    t_start = time.perf_counter()
    last_obs = (
        train_df.sort_values(["id", "day_idx"])
        .groupby("id", observed=True, as_index=False)
        .tail(28)
    )
    naive_map = (
        last_obs.groupby("id", observed=True)["sales"].last().to_dict()
    )
    ma28_map = (
        last_obs.groupby("id", observed=True)["sales"].mean().to_dict()
    )
    base_time = time.perf_counter() - t_start

    # Seasonal naive: map (id, weekday_offset) from last 7 training days
    last7 = last_obs.groupby("id", observed=True, as_index=False).tail(7).copy()
    last7["wday_key"] = last7["date"].dt.dayofweek
    snaive_map = (
        last7.set_index(["id", "wday_key"])["sales"].to_dict()
    )

    out: dict[str, tuple[pd.DataFrame, float]] = {}

    df_naive = val_df[["id", "day_idx", "sales"]].copy()
    df_naive["y_pred"] = df_naive["id"].map(naive_map).fillna(0.0).astype(float)
    out["Naive"] = (df_naive, round(base_time, 4))

    df_snaive = val_df[["id", "day_idx", "date", "sales"]].copy()
    keys = list(zip(df_snaive["id"], df_snaive["date"].dt.dayofweek))
    df_snaive["y_pred"] = [float(snaive_map.get(k, 0.0)) for k in keys]
    out["SeasonalNaive7"] = (df_snaive, round(base_time, 4))

    df_ma = val_df[["id", "day_idx", "sales"]].copy()
    df_ma["y_pred"] = df_ma["id"].map(ma28_map).fillna(0.0).astype(float)
    out["MovingAverage28"] = (df_ma, round(base_time, 4))

    return out


def train_and_evaluate_demand_models(
    processed_dir: Path | None = None,
    models_dir: Path | None = None,
    docs_dir: Path | None = None,
    max_series: int = 3000,
    val_horizon_days: int = 28,
    seed: int = DEFAULT_RANDOM_SEED,
) -> dict[str, Any]:
    """Train, compare, select, and save the M5 demand forecasting pipeline."""
    set_global_seed(seed)
    proc_path = processed_dir or DEFAULT_PATHS.processed_dir
    mod_path = (models_dir or DEFAULT_PATHS.models_dir) / "demand_forecasting"
    doc_path = docs_dir or DEFAULT_PATHS.docs_dir
    mod_path.mkdir(parents=True, exist_ok=True)
    doc_path.mkdir(parents=True, exist_ok=True)

    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    item_summary = pd.read_parquet(proc_path / "m5_item_store_summary.parquet")
    selected_ids = _select_stratified_series(item_summary, n_series=max_series, seed=seed)

    needed_cols = [
        "id",
        "item_id",
        "dept_id",
        "cat_id",
        "store_id",
        "state_id",
        "day_idx",
        "d",
        "date",
        "sales",
        "sell_price",
        "has_event",
        "snap",
    ]
    table = pq.read_table(proc_path / "m5_recent_panel.parquet", columns=needed_cols)
    mask = pc.is_in(table["id"], value_set=pa.array(selected_ids))
    panel_sub = table.filter(mask).to_pandas()
    del table
    panel_sub["date"] = pd.to_datetime(panel_sub["date"])

    max_day = int(panel_sub["day_idx"].max())
    val_start_day = max_day - val_horizon_days + 1
    logger.info(
        "Training/validating on %d stratified series | train<=d_%d | val=d_%d..d_%d",
        len(selected_ids),
        val_start_day - 1,
        val_start_day,
        max_day,
    )

    # Feature engineering on full window (strictly causal: uses only t-1 and earlier)
    feat_df, category_maps = build_m5_features(panel_sub, drop_na_lags=True)

    train_df = feat_df[feat_df["day_idx"] < val_start_day].copy()
    val_df = feat_df[feat_df["day_idx"] >= val_start_day].copy()
    val_calendar = (
        panel_sub[panel_sub["day_idx"] >= val_start_day][
            ["d", "day_idx", "date", "has_event", "snap"]
        ]
        .drop_duplicates(subset=["day_idx"])
        .sort_values("day_idx")
    )
    # Attach state snap columns from raw calendar for recursive prediction
    cal_raw = pd.read_csv(DEFAULT_PATHS.m5_dir / "calendar.csv")
    cal_raw["day_idx"] = cal_raw["d"].str.replace("d_", "", regex=False).astype(int)
    cal_raw["date"] = pd.to_datetime(cal_raw["date"])
    cal_raw["has_event"] = (
        cal_raw["event_name_1"].notna() | cal_raw["event_name_2"].notna()
    ).astype(int)
    val_cal_full = cal_raw[
        (cal_raw["day_idx"] >= val_start_day) & (cal_raw["day_idx"] <= max_day)
    ].sort_values("day_idx")

    # Baseline forecasts
    baseline_preds = _baseline_forecasts(train_df, val_df)

    # Random Forest Regressor
    rf_start = time.perf_counter()
    rf_model = RandomForestRegressor(
        n_estimators=60,
        max_depth=14,
        min_samples_leaf=10,
        max_samples=min(250_000, len(train_df)),
        n_jobs=-1,
        random_state=seed,
    )
    rf_model.fit(train_df[FEATURE_COLUMNS], train_df["sales"])
    rf_train_time = round(time.perf_counter() - rf_start, 2)
    rf_val_pred = _recursive_ml_forecast(rf_model, train_df, val_cal_full, category_maps)
    rf_eval = val_df[["id", "day_idx", "sales"]].merge(
        rf_val_pred[["id", "day_idx", "y_pred"]], on=["id", "day_idx"], how="inner"
    )

    # XGBoost Regressor
    xgb_start = time.perf_counter()
    xgb_model = XGBRegressor(
        n_estimators=220,
        max_depth=7,
        learning_rate=0.06,
        subsample=0.85,
        colsample_bytree=0.85,
        tree_method="hist",
        random_state=seed,
        n_jobs=-1,
    )
    xgb_model.fit(train_df[FEATURE_COLUMNS], train_df["sales"])
    xgb_train_time = round(time.perf_counter() - xgb_start, 2)
    xgb_val_pred = _recursive_ml_forecast(xgb_model, train_df, val_cal_full, category_maps)
    xgb_eval = val_df[["id", "day_idx", "sales"]].merge(
        xgb_val_pred[["id", "day_idx", "y_pred"]], on=["id", "day_idx"], how="inner"
    )

    model_eval_frames: dict[str, tuple[pd.DataFrame, float, Any | None]] = {
        "Naive": (baseline_preds["Naive"][0], baseline_preds["Naive"][1], None),
        "SeasonalNaive7": (
            baseline_preds["SeasonalNaive7"][0],
            baseline_preds["SeasonalNaive7"][1],
            None,
        ),
        "MovingAverage28": (
            baseline_preds["MovingAverage28"][0],
            baseline_preds["MovingAverage28"][1],
            None,
        ),
        "RandomForest": (rf_eval, rf_train_time, rf_model),
        "XGBoost": (xgb_eval, xgb_train_time, xgb_model),
    }

    comparison_rows: list[dict[str, Any]] = []
    horizon_28_scores: dict[str, dict[str, float]] = {}

    for model_name, (pred_df, train_sec, _) in model_eval_frames.items():
        for horizon in (7, 14, 28):
            h_cutoff = val_start_day + horizon - 1
            sub_eval = pred_df[pred_df["day_idx"] <= h_cutoff]
            metrics = evaluate_forecast_predictions(train_df, sub_eval)
            row = {
                "model_name": model_name,
                "forecast_horizon_days": horizon,
                "training_time_sec": train_sec,
                **metrics,
                "strengths": MODEL_PROFILES[model_name]["strengths"],
                "weaknesses": MODEL_PROFILES[model_name]["weaknesses"],
            }
            comparison_rows.append(row)
            if horizon == 28:
                horizon_28_scores[model_name] = metrics

    save_model_comparison(
        comparison_rows,
        csv_path=doc_path / "demand_model_comparison.csv",
        json_path=doc_path / "demand_model_comparison.json",
    )

    # Select winning ML/overall model on 28-day WMAPE (tie-break RMSE)
    ml_candidates = ["RandomForest", "XGBoost"]
    best_model_name = min(
        horizon_28_scores.keys(),
        key=lambda m: (horizon_28_scores[m]["wmape"], horizon_28_scores[m]["rmse"]),
    )
    # Persist the best ML model (and note if a baseline beat ML or ML won)
    best_ml_name = min(
        ml_candidates,
        key=lambda m: (horizon_28_scores[m]["wmape"], horizon_28_scores[m]["rmse"]),
    )
    winning_model_name = best_model_name if model_eval_frames[best_model_name][2] is not None else best_ml_name
    winning_model = model_eval_frames[winning_model_name][2]
    winning_eval_df = model_eval_frames[winning_model_name][0]

    # Calibrate empirical 80% residual quantiles by horizon day bucket from validation residuals
    winning_eval_df = winning_eval_df.copy()
    winning_eval_df["residual"] = winning_eval_df["sales"] - winning_eval_df["y_pred"]
    winning_eval_df["h_step"] = winning_eval_df["day_idx"] - val_start_day + 1
    residual_quantiles = {
        "q10": round(float(np.quantile(winning_eval_df["residual"], 0.10)), 4),
        "q90": round(float(np.quantile(winning_eval_df["residual"], 0.90)), 4),
        "method": "empirical_validation_residual_quantiles_80pct",
    }

    # Save artifacts
    model_file = mod_path / "demand_model.joblib"
    joblib.dump(winning_model, model_file, compress=3)

    (mod_path / "feature_list.json").write_text(
        json.dumps(FEATURE_COLUMNS, indent=2), encoding="utf-8"
    )
    (mod_path / "category_maps.json").write_text(
        json.dumps(category_maps, indent=2), encoding="utf-8"
    )
    (mod_path / "residual_quantiles.json").write_text(
        json.dumps(residual_quantiles, indent=2), encoding="utf-8"
    )
    (mod_path / "validation_metrics.json").write_text(
        json.dumps(horizon_28_scores, indent=2), encoding="utf-8"
    )

    training_config = {
        "seed": seed,
        "max_series_trained": len(selected_ids),
        "train_day_range": [int(train_df["day_idx"].min()), int(train_df["day_idx"].max())],
        "val_day_range": [int(val_start_day), int(max_day)],
        "val_horizon_days": val_horizon_days,
        "train_rows": int(len(train_df)),
        "val_rows": int(len(val_df)),
    }
    (mod_path / "training_config.json").write_text(
        json.dumps(training_config, indent=2), encoding="utf-8"
    )

    metadata = {
        "model_name": winning_model_name,
        "best_overall_on_wmape": best_model_name,
        "model_version": "1.0.0",
        "trained_at_utc": pd.Timestamp.utcnow().isoformat(),
        "artifact_path": str(model_file.name),
        "target": "sales",
        "metrics_28d": horizon_28_scores[winning_model_name],
    }
    (mod_path / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    logger.info(
        "Demand model training complete | best_overall=%s | saved_ml=%s | 28d metrics=%s",
        best_model_name,
        winning_model_name,
        horizon_28_scores[winning_model_name],
    )
    return {
        "best_overall_model": best_model_name,
        "saved_model_name": winning_model_name,
        "horizon_28_scores": horizon_28_scores,
        "residual_quantiles": residual_quantiles,
        "training_config": training_config,
    }


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    result = train_and_evaluate_demand_models()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
