"""Unit tests for inference interfaces, missing models, invalid IDs, and output schemas."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from inference.demand_inference import DemandForecastPredictor
from inference.shipment_inference import ShipmentDelayPredictor
from src.common.schemas import DemandForecastItem, ShipmentDelayPrediction


def test_missing_demand_model_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        DemandForecastPredictor(model_dir=tmp_path / "missing_demand")


def test_missing_shipment_model_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        ShipmentDelayPredictor(model_dir=tmp_path / "missing_shipment")


def test_demand_predictor_rejects_unknown_ids_and_bad_horizon(tmp_path: Path) -> None:
    # Create a tiny valid mock predictor directory? Better: test against real trained model if present,
    # or test input validation cleanly using a lightweight dummy model saved via joblib.
    import json
    import joblib
    from sklearn.dummy import DummyRegressor
    from src.feature_engineering.m5_features import FEATURE_COLUMNS

    model_dir = tmp_path / "demand_mock"
    model_dir.mkdir()
    X_dummy = np.zeros((4, len(FEATURE_COLUMNS)))
    y_dummy = np.array([1.0, 2.0, 3.0, 4.0])
    reg = DummyRegressor(strategy="mean").fit(X_dummy, y_dummy)
    joblib.dump(reg, model_dir / "demand_model.joblib")
    (model_dir / "feature_list.json").write_text(json.dumps(FEATURE_COLUMNS), encoding="utf-8")
    (model_dir / "category_maps.json").write_text(
        json.dumps({"store_id": {"CA_1": 0}, "cat_id": {"FOODS": 0}, "dept_id": {"FOODS_1": 0}, "state_id": {"CA": 0}, "item_id": {"FOODS_1_001": 0}}),
        encoding="utf-8",
    )
    (model_dir / "model_metadata.json").write_text(
        json.dumps({"model_name": "Dummy", "model_version": "1.0.0"}), encoding="utf-8"
    )
    (model_dir / "residual_quantiles.json").write_text(
        json.dumps({"q10": -1.0, "q90": 1.0, "method": "empirical_validation_residual_quantiles_80pct"}),
        encoding="utf-8",
    )

    predictor = DemandForecastPredictor(model_dir=model_dir)
    dates = pd.date_range("2016-01-01", periods=30, freq="D")
    panel = pd.DataFrame(
        {
            "id": ["FOODS_1_001_CA_1_evaluation"] * 30,
            "item_id": ["FOODS_1_001"] * 30,
            "dept_id": ["FOODS_1"] * 30,
            "cat_id": ["FOODS"] * 30,
            "store_id": ["CA_1"] * 30,
            "state_id": ["CA"] * 30,
            "day_idx": list(range(1, 31)),
            "date": dates,
            "sales": [2.0] * 30,
            "sell_price": [3.5] * 30,
        }
    )
    cal = pd.DataFrame(
        {
            "d": [f"d_{i}" for i in range(1, 60)],
            "date": pd.date_range("2016-01-01", periods=59, freq="D"),
            "event_name_1": [None] * 59,
            "event_name_2": [None] * 59,
            "snap_CA": [0] * 59,
            "snap_TX": [0] * 59,
            "snap_WI": [0] * 59,
        }
    )

    with pytest.raises(ValueError):
        predictor.predict("FOODS_1_001", "CA_1", horizon_days=0, panel_df=panel, calendar_df=cal)

    with pytest.raises(KeyError, match="Unknown store_id"):
        predictor.predict("FOODS_1_001", "BAD_STORE", horizon_days=7, panel_df=panel, calendar_df=cal)

    with pytest.raises(KeyError, match="Unknown product_id"):
        predictor.predict("BAD_ITEM", "CA_1", horizon_days=7, panel_df=panel, calendar_df=cal)

    res = predictor.predict("FOODS_1_001", "CA_1", horizon_days=7, panel_df=panel, calendar_df=cal)
    assert len(res["daily_forecasts"]) == 7
    assert res["forecast_horizon_days"] == 7
    for item in res["daily_forecasts"]:
        DemandForecastItem(**item)


def test_shipment_predictor_rejects_missing_shipment_id(tmp_path: Path) -> None:
    import json
    import joblib
    from sklearn.dummy import DummyClassifier, DummyRegressor

    model_dir = tmp_path / "ship_mock"
    model_dir.mkdir()
    feats = {
        "numeric_features": ["Days for shipment (scheduled)"],
        "categorical_features": ["Shipping Mode"],
    }
    X = pd.DataFrame({"Days for shipment (scheduled)": [2, 4], "Shipping Mode": ["First Class", "Standard Class"]})
    # Wrap minimal pipeline-like estimators
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder

    pre = ColumnTransformer([("num", "passthrough", ["Days for shipment (scheduled)"]), ("cat", OneHotEncoder(handle_unknown="ignore"), ["Shipping Mode"])])
    clf = Pipeline([("pre", pre), ("m", DummyClassifier(strategy="prior"))]).fit(X, [0, 1])
    reg = Pipeline([("pre", pre), ("m", DummyRegressor(strategy="mean"))]).fit(X, [0.0, 1.0])
    joblib.dump(clf, model_dir / "shipment_classifier.joblib")
    joblib.dump(reg, model_dir / "shipment_regressor.joblib")
    (model_dir / "feature_list.json").write_text(json.dumps(feats), encoding="utf-8")
    (model_dir / "model_metadata.json").write_text(json.dumps({"classifier_name": "Dummy", "model_version": "1.0.0"}), encoding="utf-8")
    (model_dir / "top_risk_factors.json").write_text(json.dumps([{"feature": "Shipping Mode", "importance": 1.0}]), encoding="utf-8")

    pred = ShipmentDelayPredictor(model_dir=model_dir)
    with pytest.raises(ValueError, match="shipment_id"):
        pred.predict({})

    out = pred.predict({"shipment_id": "SH-99", "scheduled_shipping_days": 3, "shipping_mode": "UnseenMode"})
    ShipmentDelayPrediction(**out)
