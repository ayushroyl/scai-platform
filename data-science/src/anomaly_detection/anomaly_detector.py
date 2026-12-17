"""Supply chain anomaly detection across shipments, orders/costs, and product demand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

from src.common.config import DEFAULT_PATHS, DEFAULT_RANDOM_SEED
from src.common.schemas import AnomalyDetectionResult
from src.common.utils import get_logger

logger = get_logger(__name__)


def _modified_z_scores(X: np.ndarray) -> np.ndarray:
    """Compute robust MAD-based modified z-score magnitude per row (max across features)."""
    medians = np.median(X, axis=0)
    mad = np.median(np.abs(X - medians), axis=0)
    # Fallback to std if MAD is 0 on discrete/sparse columns
    stds = np.std(X, axis=0)
    scale = np.where(mad > 1e-6, 1.4826 * mad, np.where(stds > 1e-6, stds, 1.0))
    z = np.abs((X - medians) / scale)
    return z.max(axis=1)


def detect_multivariate_anomalies(
    df: pd.DataFrame,
    id_col: str,
    entity_type: str,
    feature_cols: list[str],
    anomaly_type_label: str,
    contamination: float = 0.02,
    z_threshold: float = 3.5,
    seed: int = DEFAULT_RANDOM_SEED,
    save_prefix: Path | None = None,
) -> list[dict[str, Any]]:
    """Run Isolation Forest, Local Outlier Factor, and robust Statistical Z-score detection."""
    if df.empty:
        raise ValueError(f"Empty dataframe passed for {entity_type} anomaly detection.")

    work = df.dropna(subset=feature_cols).copy()
    if work.empty:
        raise ValueError(f"All rows had missing values in {feature_cols}.")

    X_raw = work[feature_cols].to_numpy(dtype=float)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_raw)

    iso = IsolationForest(
        contamination=contamination,
        n_estimators=150,
        random_state=seed,
        n_jobs=-1,
    )
    iso_preds = iso.fit_predict(X_scaled) == -1
    iso_scores = -iso.score_samples(X_scaled)  # higher = more anomalous

    n_neighbors = min(25, max(5, len(work) - 1))
    lof = LocalOutlierFactor(
        n_neighbors=n_neighbors,
        contamination=contamination,
        n_jobs=-1,
    )
    lof_preds = lof.fit_predict(X_scaled) == -1

    stat_z = _modified_z_scores(X_raw)
    stat_preds = stat_z >= z_threshold

    consensus = iso_preds.astype(int) + lof_preds.astype(int) + stat_preds.astype(int)

    if save_prefix is not None:
        save_prefix.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {"scaler": scaler, "isolation_forest": iso, "feature_cols": feature_cols},
            save_prefix,
            compress=3,
        )

    results: list[dict[str, Any]] = []
    # Return flagged anomalies (consensus >= 2 or severe statistical outlier) plus summary counts
    for idx, (_, row) in enumerate(work.iterrows()):
        votes = int(consensus[idx])
        is_anom = votes >= 2
        if not is_anom:
            continue

        if votes == 3 or stat_z[idx] >= 6.0:
            severity = "HIGH"
        elif votes == 2:
            severity = "MEDIUM"
        else:
            severity = "LOW"

        supporting = {col: round(float(row[col]), 3) for col in feature_cols}
        supporting["modified_z_max"] = round(float(stat_z[idx]), 2)
        supporting["detectors_flagged"] = [
            name
            for name, flag in (
                ("IsolationForest", bool(iso_preds[idx])),
                ("LocalOutlierFactor", bool(lof_preds[idx])),
                ("RobustZScore", bool(stat_preds[idx])),
            )
            if flag
        ]
        supporting["interpretation_note"] = (
            "Statistical outlier flagged for operational review; not confirmed fraud or disruption."
        )

        rec = AnomalyDetectionResult(
            entity_id=str(row[id_col]),
            entity_type=entity_type,
            anomaly_detected=True,
            anomaly_type=anomaly_type_label,
            severity=severity,
            anomaly_score=round(float(iso_scores[idx]), 4),
            detector_consensus=votes,
            supporting_features=supporting,
        )
        results.append(rec.model_dump())

    return results


def run_supply_chain_anomaly_detection(
    dataco_sample_n: int = 15000,
    olist_sample_n: int = 15000,
    seed: int = DEFAULT_RANDOM_SEED,
) -> dict[str, Any]:
    """Detect anomalies across shipment delays, shipping costs/orders, and product demand."""
    mod_dir = DEFAULT_PATHS.models_dir / "anomaly_detection"
    mod_dir.mkdir(parents=True, exist_ok=True)
    all_anomalies: list[dict[str, Any]] = []
    domain_summaries: dict[str, Any] = {}

    # 1. DataCo: Shipment delays, delivery durations, order quantities
    dc_path = DEFAULT_PATHS.dataco_dir / "DataCoSupplyChainDataset.csv"
    if dc_path.exists():
        dc = pd.read_csv(
            dc_path,
            encoding="latin1",
            usecols=[
                "Order Id",
                "Days for shipping (real)",
                "Days for shipment (scheduled)",
                "Order Item Quantity",
                "Sales",
                "Order Item Discount Rate",
                "Delivery Status",
            ],
        )
        dc = dc[dc["Delivery Status"] != "Shipping canceled"].copy()
        dc["delay_days"] = dc["Days for shipping (real)"] - dc["Days for shipment (scheduled)"]
        dc_sample = dc.sample(n=min(dataco_sample_n, len(dc)), random_state=seed)
        dc_feats = [
            "Days for shipping (real)",
            "delay_days",
            "Order Item Quantity",
            "Sales",
            "Order Item Discount Rate",
        ]
        dc_anoms = detect_multivariate_anomalies(
            dc_sample,
            id_col="Order Id",
            entity_type="shipment_order",
            feature_cols=dc_feats,
            anomaly_type_label="ShipmentDelayOrOrderAnomaly",
            contamination=0.02,
            seed=seed,
            save_prefix=mod_dir / "shipment_order_anomaly_detector.joblib",
        )
        all_anomalies.extend(dc_anoms)
        domain_summaries["dataco_shipment_orders"] = {
            "rows_evaluated": int(len(dc_sample)),
            "anomalies_flagged": len(dc_anoms),
        }

    # 2. Olist: Shipping freight cost anomalies vs product price
    olist_items = DEFAULT_PATHS.olist_dir / "olist_order_items_dataset.csv"
    if olist_items.exists():
        items = pd.read_csv(olist_items, usecols=["order_id", "price", "freight_value"])
        items["freight_to_price_ratio"] = items["freight_value"] / items["price"].clip(lower=0.5)
        ol_sample = items.sample(n=min(olist_sample_n, len(items)), random_state=seed)
        ol_anoms = detect_multivariate_anomalies(
            ol_sample,
            id_col="order_id",
            entity_type="olist_freight_order",
            feature_cols=["price", "freight_value", "freight_to_price_ratio"],
            anomaly_type_label="ShippingCostAnomaly",
            contamination=0.02,
            seed=seed,
            save_prefix=mod_dir / "shipping_cost_anomaly_detector.joblib",
        )
        all_anomalies.extend(ol_anoms)
        domain_summaries["olist_shipping_costs"] = {
            "rows_evaluated": int(len(ol_sample)),
            "anomalies_flagged": len(ol_anoms),
        }

    # 3. M5: Product demand spikes / drops using daily store-category totals
    daily_agg_path = DEFAULT_PATHS.processed_dir / "m5_eda_daily_agg.parquet"
    if daily_agg_path.exists():
        daily = pd.read_parquet(daily_agg_path)
        daily["entity_key"] = daily["store_id"].astype(str) + "_" + daily["dept_id"].astype(str) + "_" + daily["d"].astype(str)
        daily["zero_rate"] = daily["zero_sales_count"] / daily["total_series"].clip(lower=1)
        m5_anoms = detect_multivariate_anomalies(
            daily.tail(min(15000, len(daily))),
            id_col="entity_key",
            entity_type="m5_store_dept_day",
            feature_cols=["total_sales", "active_items", "zero_rate"],
            anomaly_type_label="ProductDemandAnomaly",
            contamination=0.015,
            seed=seed,
            save_prefix=mod_dir / "demand_anomaly_detector.joblib",
        )
        all_anomalies.extend(m5_anoms)
        domain_summaries["m5_product_demand"] = {
            "rows_evaluated": int(min(15000, len(daily))),
            "anomalies_flagged": len(m5_anoms),
        }

    # 4. Synthetic inventory movement / coverage imbalance check if present
    inv_rec_path = DEFAULT_PATHS.synthetic_dir / "inventory_recommendations.csv"
    if inv_rec_path.exists():
        inv = pd.read_csv(inv_rec_path)
        inv["entity_key"] = inv["store_id"].astype(str) + "_" + inv["product_id"].astype(str)
        inv_anoms = detect_multivariate_anomalies(
            inv,
            id_col="entity_key",
            entity_type="synthetic_inventory_sku",
            feature_cols=[
                "current_stock_assumption",
                "forecast_daily_demand",
                "stockout_risk_score",
            ],
            anomaly_type_label="InventoryImbalanceAnomaly",
            contamination=0.03,
            seed=seed,
            save_prefix=mod_dir / "inventory_anomaly_detector.joblib",
        )
        all_anomalies.extend(inv_anoms)
        domain_summaries["synthetic_inventory"] = {
            "rows_evaluated": int(len(inv)),
            "anomalies_flagged": len(inv_anoms),
        }

    report = {
        "total_anomalies_flagged": len(all_anomalies),
        "domain_summaries": domain_summaries,
        "sample_anomalies": all_anomalies[:30],
    }
    (DEFAULT_PATHS.docs_dir / "anomaly_detection_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    logger.info("Anomaly detection complete | total_flagged=%d", len(all_anomalies))
    return report


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    report = run_supply_chain_anomaly_detection()
    print(json.dumps(report["domain_summaries"], indent=2))


if __name__ == "__main__":
    main()
