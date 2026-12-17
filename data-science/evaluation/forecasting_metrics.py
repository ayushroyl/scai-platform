"""Forecasting evaluation metrics: MAE, RMSE, WMAPE, and M5-compatible RMSSE."""

from __future__ import annotations

import numpy as np
import pandas as pd


def mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    y_t = np.asarray(y_true, dtype=np.float64)
    y_p = np.asarray(y_pred, dtype=np.float64)
    return float(np.mean(np.abs(y_t - y_p)))


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    y_t = np.asarray(y_true, dtype=np.float64)
    y_p = np.asarray(y_pred, dtype=np.float64)
    return float(np.sqrt(np.mean((y_t - y_p) ** 2)))


def wmape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Weighted Mean Absolute Percentage Error: sum(|y - y_hat|) / sum(|y|)."""
    y_t = np.asarray(y_true, dtype=np.float64)
    y_p = np.asarray(y_pred, dtype=np.float64)
    denom = float(np.sum(np.abs(y_t)))
    if denom == 0.0:
        return 0.0
    return float(np.sum(np.abs(y_t - y_p)) / denom)


def compute_rmsse(
    train_df: pd.DataFrame,
    eval_df: pd.DataFrame,
    y_pred_col: str = "y_pred",
    id_col: str = "id",
    target_col: str = "sales",
    time_col: str = "day_idx",
) -> float:
    """Compute M5-compatible mean RMSSE across series.

    For each series, denominator is the mean squared 1-step naive difference
    computed on the in-sample training period after trimming leading zeros.
    """
    train_sorted = train_df.sort_values([id_col, time_col])
    eval_sorted = eval_df.sort_values([id_col, time_col])

    # Compute per-series naive MSE scale on training window
    scales: dict[str, float] = {}
    for sid, grp in train_sorted.groupby(id_col, observed=True, sort=False):
        vals = grp[target_col].to_numpy(dtype=np.float64)
        nz = np.flatnonzero(vals > 0)
        if len(nz) > 0:
            vals = vals[nz[0]:]
        if len(vals) < 2:
            continue
        diff_sq = np.diff(vals) ** 2
        denom = float(np.mean(diff_sq))
        if denom > 0.0:
            scales[str(sid)] = denom

    rmsse_vals: list[float] = []
    for sid, grp in eval_sorted.groupby(id_col, observed=True, sort=False):
        denom = scales.get(str(sid))
        if denom is None:
            continue
        err_sq = (
            grp[target_col].to_numpy(dtype=np.float64)
            - grp[y_pred_col].to_numpy(dtype=np.float64)
        ) ** 2
        rmsse_vals.append(float(np.sqrt(np.mean(err_sq) / denom)))

    return float(np.mean(rmsse_vals)) if rmsse_vals else float("nan")


def evaluate_forecast_predictions(
    train_df: pd.DataFrame,
    eval_df: pd.DataFrame,
    y_pred_col: str = "y_pred",
    target_col: str = "sales",
) -> dict[str, float]:
    """Compute all forecasting evaluation metrics on an evaluation dataframe."""
    y_true = eval_df[target_col].to_numpy(dtype=np.float64)
    y_pred = eval_df[y_pred_col].to_numpy(dtype=np.float64)
    return {
        "mae": round(mae(y_true, y_pred), 4),
        "rmse": round(rmse(y_true, y_pred), 4),
        "wmape": round(wmape(y_true, y_pred), 4),
        "rmsse": round(
            compute_rmsse(train_df, eval_df, y_pred_col=y_pred_col, target_col=target_col),
            4,
        ),
    }
