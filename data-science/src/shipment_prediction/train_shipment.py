"""Train and evaluate Shipment Delay Prediction models (DataCo + Olist benchmark) without leakage."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier, XGBRegressor

from evaluation.classification_metrics import (
    evaluate_delay_classifier,
    evaluate_delay_regressor,
)
from evaluation.model_comparison import save_model_comparison
from src.common.config import DEFAULT_PATHS, DEFAULT_RANDOM_SEED
from src.common.utils import get_logger, set_global_seed

logger = get_logger(__name__)

# Strictly pre-delivery features known at order / scheduling time.
# NOTE: 'shipping date (DateOrders)' has 0.9974 correlation with real shipping days
# in DataCo and is excluded alongside 'Days for shipping (real)' and 'Delivery Status'
# to prevent post-delivery target leakage.
DATACO_NUMERIC_FEATURES = [
    "Days for shipment (scheduled)",
    "Order Item Quantity",
    "Order Item Product Price",
    "Order Item Discount Rate",
    "Sales",
    "Latitude",
    "Longitude",
    "order_dayofweek",
    "order_month",
    "order_hour",
    "is_weekend",
]

DATACO_CATEGORICAL_FEATURES = [
    "Shipping Mode",
    "Type",
    "Market",
    "Order Region",
    "Customer Segment",
    "Department Name",
    "Category Name",
]

DATACO_FORBIDDEN_LEAKAGE_COLS = {
    "Days for shipping (real)",
    "Delivery Status",
    "Order Status",
    "Late_delivery_risk",
    "shipping date (DateOrders)",
}


def load_dataco_for_delay(dataco_dir: Path | None = None) -> pd.DataFrame:
    """Load DataCo dataset, remove canceled shipments, and engineer leak-free pre-delivery features."""
    base = dataco_dir or DEFAULT_PATHS.dataco_dir
    csv_path = base / "DataCoSupplyChainDataset.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"DataCo dataset not found at '{csv_path}'.")

    df = pd.read_csv(csv_path, encoding="latin1")
    # Exclude canceled shipments because they never entered physical transit
    df = df[df["Delivery Status"] != "Shipping canceled"].copy()

    df["order_dt"] = pd.to_datetime(df["order date (DateOrders)"])
    df = df.sort_values("order_dt").reset_index(drop=True)

    df["order_dayofweek"] = df["order_dt"].dt.dayofweek.astype("int8")
    df["order_month"] = df["order_dt"].dt.month.astype("int8")
    df["order_hour"] = df["order_dt"].dt.hour.astype("int8")
    df["is_weekend"] = (df["order_dayofweek"] >= 5).astype("int8")

    # Targets
    df["delay_days"] = (
        df["Days for shipping (real)"] - df["Days for shipment (scheduled)"]
    ).astype("float32")
    df["is_delayed"] = (df["delay_days"] > 0).astype("int8")

    return df


def _build_preprocessor(
    num_cols: list[str],
    cat_cols: list[str],
    scale_numeric: bool = True,
) -> ColumnTransformer:
    num_steps: list[tuple[str, Any]] = [("imputer", SimpleImputer(strategy="median"))]
    if scale_numeric:
        num_steps.append(("scaler", StandardScaler()))
    cat_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="Unknown")),
            ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=True)),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", Pipeline(num_steps), num_cols),
            ("cat", cat_pipe, cat_cols),
        ]
    )


def _extract_top_features(pipeline: Pipeline, top_k: int = 12) -> list[dict[str, Any]]:
    """Extract top feature importances or absolute coefficients from a fitted pipeline."""
    pre: ColumnTransformer = pipeline.named_steps["preprocessor"]
    est = pipeline.named_steps["model"]
    feat_names = pre.get_feature_names_out()

    if hasattr(est, "feature_importances_"):
        scores = np.asarray(est.feature_importances_, dtype=float)
    elif hasattr(est, "coef_"):
        scores = np.abs(np.asarray(est.coef_, dtype=float)).ravel()
    else:
        return []

    idx = np.argsort(scores)[::-1][:top_k]
    return [
        {"feature": str(feat_names[i]), "importance": round(float(scores[i]), 5)}
        for i in idx
    ]


def evaluate_olist_delay_benchmark(olist_dir: Path | None = None) -> dict[str, Any]:
    """Run a secondary pre-delivery delay benchmark on Olist orders/items."""
    base = olist_dir or DEFAULT_PATHS.olist_dir
    orders_path = base / "olist_orders_dataset.csv"
    items_path = base / "olist_order_items_dataset.csv"
    sellers_path = base / "olist_sellers_dataset.csv"
    if not (orders_path.exists() and items_path.exists() and sellers_path.exists()):
        return {"available": False}

    orders = pd.read_csv(
        orders_path,
        parse_dates=[
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ],
    )
    orders = orders[orders["order_status"] == "delivered"].dropna(
        subset=[
            "order_purchase_timestamp",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ]
    )
    items = pd.read_csv(items_path)
    sellers = pd.read_csv(sellers_path)
    customers = pd.read_csv(base / "olist_customers_dataset.csv")

    item_agg = (
        items.groupby("order_id", as_index=False)
        .agg(
            item_count=("order_item_id", "count"),
            total_price=("price", "sum"),
            total_freight=("freight_value", "sum"),
            primary_seller_id=("seller_id", "first"),
        )
    )
    df = (
        orders.merge(item_agg, on="order_id", how="inner")
        .merge(
            sellers[["seller_id", "seller_state"]].rename(
                columns={"seller_id": "primary_seller_id"}
            ),
            on="primary_seller_id",
            how="left",
        )
        .merge(customers[["customer_id", "customer_state"]], on="customer_id", how="left")
    )
    df = df.sort_values("order_purchase_timestamp").reset_index(drop=True)
    df["estimated_lead_days"] = (
        df["order_estimated_delivery_date"] - df["order_purchase_timestamp"]
    ).dt.total_seconds() / 86400.0
    df["approval_lag_hours"] = (
        (df["order_approved_at"] - df["order_purchase_timestamp"]).dt.total_seconds()
        / 3600.0
    ).fillna(0.0)
    df["same_state"] = (df["seller_state"] == df["customer_state"]).astype("int8")
    df["order_month"] = df["order_purchase_timestamp"].dt.month.astype("int8")
    df["order_dayofweek"] = df["order_purchase_timestamp"].dt.dayofweek.astype("int8")
    df["is_delayed"] = (
        df["order_delivered_customer_date"] > df["order_estimated_delivery_date"]
    ).astype("int8")

    num_cols = [
        "item_count",
        "total_price",
        "total_freight",
        "estimated_lead_days",
        "approval_lag_hours",
        "same_state",
        "order_month",
        "order_dayofweek",
    ]
    cat_cols = ["seller_state", "customer_state"]
    split = int(len(df) * 0.8)
    train_df, test_df = df.iloc[:split], df.iloc[split:]

    pipe = Pipeline(
        steps=[
            ("preprocessor", _build_preprocessor(num_cols, cat_cols, scale_numeric=False)),
            (
                "model",
                XGBClassifier(
                    n_estimators=150,
                    max_depth=5,
                    learning_rate=0.06,
                    scale_pos_weight=float(
                        (train_df["is_delayed"] == 0).sum()
                        / max((train_df["is_delayed"] == 1).sum(), 1)
                    ),
                    random_state=DEFAULT_RANDOM_SEED,
                    n_jobs=-1,
                    eval_metric="logloss",
                ),
            ),
        ]
    )
    pipe.fit(train_df[num_cols + cat_cols], train_df["is_delayed"])
    probs = pipe.predict_proba(test_df[num_cols + cat_cols])[:, 1]
    metrics = evaluate_delay_classifier(test_df["is_delayed"].to_numpy(), probs)
    return {
        "available": True,
        "rows_evaluated": int(len(df)),
        "late_rate": round(float(df["is_delayed"].mean()), 4),
        "xgboost_metrics": metrics,
    }


def train_and_evaluate_shipment_models(
    dataco_dir: Path | None = None,
    models_dir: Path | None = None,
    docs_dir: Path | None = None,
    seed: int = DEFAULT_RANDOM_SEED,
) -> dict[str, Any]:
    """Train LogisticRegression, RandomForest, and XGBoost on DataCo without target leakage."""
    set_global_seed(seed)
    mod_path = (models_dir or DEFAULT_PATHS.models_dir) / "shipment_delay"
    doc_path = docs_dir or DEFAULT_PATHS.docs_dir
    mod_path.mkdir(parents=True, exist_ok=True)
    doc_path.mkdir(parents=True, exist_ok=True)

    df = load_dataco_for_delay(dataco_dir)
    feature_cols = DATACO_NUMERIC_FEATURES + DATACO_CATEGORICAL_FEATURES
    assert not (set(feature_cols) & DATACO_FORBIDDEN_LEAKAGE_COLS)

    split_idx = int(len(df) * 0.8)
    train_df = df.iloc[:split_idx].copy()
    test_df = df.iloc[split_idx:].copy()
    y_train = train_df["is_delayed"].to_numpy()
    y_test = test_df["is_delayed"].to_numpy()

    classifiers: dict[str, Pipeline] = {
        "LogisticRegression": Pipeline(
            steps=[
                (
                    "preprocessor",
                    _build_preprocessor(
                        DATACO_NUMERIC_FEATURES, DATACO_CATEGORICAL_FEATURES, scale_numeric=True
                    ),
                ),
                ("model", LogisticRegression(max_iter=500, random_state=seed)),
            ]
        ),
        "RandomForest": Pipeline(
            steps=[
                (
                    "preprocessor",
                    _build_preprocessor(
                        DATACO_NUMERIC_FEATURES, DATACO_CATEGORICAL_FEATURES, scale_numeric=False
                    ),
                ),
                (
                    "model",
                    RandomForestClassifier(
                        n_estimators=120,
                        max_depth=14,
                        min_samples_leaf=8,
                        n_jobs=-1,
                        random_state=seed,
                    ),
                ),
            ]
        ),
        "XGBoost": Pipeline(
            steps=[
                (
                    "preprocessor",
                    _build_preprocessor(
                        DATACO_NUMERIC_FEATURES, DATACO_CATEGORICAL_FEATURES, scale_numeric=False
                    ),
                ),
                (
                    "model",
                    XGBClassifier(
                        n_estimators=200,
                        max_depth=6,
                        learning_rate=0.06,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        random_state=seed,
                        n_jobs=-1,
                        eval_metric="logloss",
                    ),
                ),
            ]
        ),
    }

    clf_rows: list[dict[str, Any]] = []
    clf_metrics_map: dict[str, dict[str, float]] = {}

    for name, pipe in classifiers.items():
        t0 = time.perf_counter()
        pipe.fit(train_df[feature_cols], y_train)
        train_sec = round(time.perf_counter() - t0, 2)
        probs = pipe.predict_proba(test_df[feature_cols])[:, 1]
        metrics = evaluate_delay_classifier(y_test, probs)
        clf_metrics_map[name] = metrics
        clf_rows.append(
            {
                "model_name": name,
                "task": "delay_classification",
                "training_time_sec": train_sec,
                **metrics,
            }
        )
        logger.info("Shipment Classifier %s | metrics=%s", name, metrics)

    best_clf_name = max(
        clf_metrics_map.keys(),
        key=lambda m: (clf_metrics_map[m]["roc_auc"], clf_metrics_map[m]["f1_score"]),
    )
    best_clf = classifiers[best_clf_name]

    # Train delay duration regressors (days)
    y_reg_train = train_df["delay_days"].to_numpy()
    y_reg_test = test_df["delay_days"].to_numpy()

    regressors: dict[str, Pipeline] = {
        "Ridge": Pipeline(
            steps=[
                (
                    "preprocessor",
                    _build_preprocessor(
                        DATACO_NUMERIC_FEATURES, DATACO_CATEGORICAL_FEATURES, scale_numeric=True
                    ),
                ),
                ("model", Ridge(alpha=1.0)),
            ]
        ),
        "RandomForestRegressor": Pipeline(
            steps=[
                (
                    "preprocessor",
                    _build_preprocessor(
                        DATACO_NUMERIC_FEATURES, DATACO_CATEGORICAL_FEATURES, scale_numeric=False
                    ),
                ),
                (
                    "model",
                    RandomForestRegressor(
                        n_estimators=100,
                        max_depth=12,
                        min_samples_leaf=10,
                        n_jobs=-1,
                        random_state=seed,
                    ),
                ),
            ]
        ),
        "XGBRegressor": Pipeline(
            steps=[
                (
                    "preprocessor",
                    _build_preprocessor(
                        DATACO_NUMERIC_FEATURES, DATACO_CATEGORICAL_FEATURES, scale_numeric=False
                    ),
                ),
                (
                    "model",
                    XGBRegressor(
                        n_estimators=200,
                        max_depth=6,
                        learning_rate=0.06,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        random_state=seed,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
    }

    reg_rows: list[dict[str, Any]] = []
    reg_metrics_map: dict[str, dict[str, float]] = {}

    for name, pipe in regressors.items():
        t0 = time.perf_counter()
        pipe.fit(train_df[feature_cols], y_reg_train)
        train_sec = round(time.perf_counter() - t0, 2)
        preds = pipe.predict(test_df[feature_cols])
        metrics = evaluate_delay_regressor(y_reg_test, preds)
        reg_metrics_map[name] = metrics
        reg_rows.append(
            {
                "model_name": name,
                "task": "delay_duration_days",
                "training_time_sec": train_sec,
                **metrics,
            }
        )
        logger.info("Shipment Regressor %s | metrics=%s", name, metrics)

    best_reg_name = min(
        reg_metrics_map.keys(),
        key=lambda m: (reg_metrics_map[m]["rmse_days"], reg_metrics_map[m]["mae_days"]),
    )
    best_reg = regressors[best_reg_name]

    save_model_comparison(
        clf_rows + reg_rows,
        csv_path=doc_path / "shipment_model_comparison.csv",
        json_path=doc_path / "shipment_model_comparison.json",
    )

    top_features = _extract_top_features(best_clf, top_k=12)
    olist_bench = evaluate_olist_delay_benchmark()

    # Save artifacts
    joblib.dump(best_clf, mod_path / "shipment_classifier.joblib", compress=3)
    joblib.dump(best_reg, mod_path / "shipment_regressor.joblib", compress=3)
    (mod_path / "feature_list.json").write_text(
        json.dumps(
            {
                "numeric_features": DATACO_NUMERIC_FEATURES,
                "categorical_features": DATACO_CATEGORICAL_FEATURES,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (mod_path / "top_risk_factors.json").write_text(
        json.dumps(top_features, indent=2), encoding="utf-8"
    )
    metadata = {
        "classifier_name": best_clf_name,
        "regressor_name": best_reg_name,
        "model_version": "1.0.0",
        "dataset": "DataCoSupplyChainDataset",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "classifier_metrics": clf_metrics_map,
        "regressor_metrics": reg_metrics_map,
        "olist_benchmark": olist_bench,
    }
    (mod_path / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    return metadata


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    result = train_and_evaluate_shipment_models()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
