"""Unit tests for feature engineering, data leakage prevention, metrics, and reproducibility."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from evaluation.forecasting_metrics import compute_rmsse, mae, rmse, wmape
from src.common.utils import set_global_seed
from src.feature_engineering.m5_features import (
    FEATURE_COLUMNS,
    build_m5_features,
    encode_categorical_codes,
)


def _make_sample_panel(n_days: int = 40) -> pd.DataFrame:
    dates = pd.date_range("2016-01-01", periods=n_days, freq="D")
    return pd.DataFrame(
        {
            "id": ["FOODS_1_001_CA_1_evaluation"] * n_days,
            "item_id": ["FOODS_1_001"] * n_days,
            "dept_id": ["FOODS_1"] * n_days,
            "cat_id": ["FOODS"] * n_days,
            "store_id": ["CA_1"] * n_days,
            "state_id": ["CA"] * n_days,
            "day_idx": list(range(1, n_days + 1)),
            "date": dates,
            "sales": [float(i) for i in range(1, n_days + 1)],
            "sell_price": [2.5] * n_days,
            "has_event": [0] * n_days,
            "snap": [0] * n_days,
        }
    )


def test_build_features_no_future_leakage() -> None:
    """Mutating future sales on day t must NOT change lag or rolling features on day t."""
    df_a = _make_sample_panel(40)
    df_b = df_a.copy()
    # Corrupt day 35..40 sales in df_b; features on day 35 must remain identical!
    df_b.loc[df_b["day_idx"] >= 35, "sales"] = 9999.0

    feat_a, _ = build_m5_features(df_a, drop_na_lags=True)
    feat_b, _ = build_m5_features(df_b, drop_na_lags=True)

    row_a = feat_a[feat_a["day_idx"] == 35][FEATURE_COLUMNS].reset_index(drop=True)
    row_b = feat_b[feat_b["day_idx"] == 35][FEATURE_COLUMNS].reset_index(drop=True)
    pd.testing.assert_frame_equal(row_a, row_b)


def test_build_features_empty_dataframe_raises() -> None:
    empty_df = _make_sample_panel(5).iloc[0:0]
    with pytest.raises(ValueError, match="empty"):
        build_m5_features(empty_df)


def test_build_features_invalid_date_format_raises() -> None:
    df = _make_sample_panel(35)
    df["date"] = "not-a-date"
    with pytest.raises(Exception):
        build_m5_features(df)


def test_unseen_category_maps_to_minus_one() -> None:
    df = _make_sample_panel(32)
    _, maps = encode_categorical_codes(df)
    unseen_df = df.head(1).copy()
    unseen_df["store_id"] = "UNKNOWN_STORE_99"
    unseen_df["item_id"] = "UNSEEN_ITEM_999"
    encoded, _ = encode_categorical_codes(unseen_df, category_maps=maps)
    assert int(encoded["store_code"].iloc[0]) == -1
    assert int(encoded["item_code"].iloc[0]) == -1


def test_forecasting_metrics_values() -> None:
    y_true = np.array([10.0, 20.0, 30.0])
    y_pred = np.array([12.0, 18.0, 30.0])
    assert pytest.approx(mae(y_true, y_pred), rel=1e-5) == 4.0 / 3.0
    assert pytest.approx(rmse(y_true, y_pred), rel=1e-5) == np.sqrt(8.0 / 3.0)
    assert pytest.approx(wmape(y_true, y_pred), rel=1e-5) == 4.0 / 60.0

    train = _make_sample_panel(30)
    ev = pd.DataFrame({"id": ["FOODS_1_001_CA_1_evaluation"] * 3, "day_idx": [31, 32, 33], "sales": [31.0, 32.0, 33.0], "y_pred": [30.0, 31.0, 32.0]})
    assert pytest.approx(compute_rmsse(train, ev), rel=1e-5) == 1.0


def test_reproducibility_seed() -> None:
    set_global_seed(42)
    a = np.random.rand(5)
    set_global_seed(42)
    b = np.random.rand(5)
    np.testing.assert_allclose(a, b)
