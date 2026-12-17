"""Transparent multi-factor supplier reliability analysis on the Olist dataset."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.common.config import DEFAULT_PATHS
from src.common.schemas import SupplierReliabilityResult
from src.common.utils import get_logger

logger = get_logger(__name__)

# Transparent, auditable weights summing to 1.0
RELIABILITY_WEIGHTS = {
    "on_time_delivery_rate": 0.35,
    "order_fulfilment_rate": 0.25,
    "dispatch_on_time_rate": 0.20,
    "lead_time_stability": 0.10,
    "review_quality_norm": 0.10,
}


def compute_supplier_reliability(
    olist_dir: Path | None = None,
    output_dir: Path | None = None,
    min_orders_for_low_risk: int = 5,
) -> pd.DataFrame:
    """Compute per-seller reliability metrics, transparent scores, and risk explanations."""
    base = olist_dir or DEFAULT_PATHS.olist_dir
    out_dir = output_dir or DEFAULT_PATHS.processed_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    orders = pd.read_csv(
        base / "olist_orders_dataset.csv",
        parse_dates=[
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ],
    )
    items = pd.read_csv(
        base / "olist_order_items_dataset.csv",
        parse_dates=["shipping_limit_date"],
    )
    sellers = pd.read_csv(base / "olist_sellers_dataset.csv")

    reviews_path = base / "olist_order_reviews_dataset.csv"
    if reviews_path.exists():
        reviews = (
            pd.read_csv(reviews_path, usecols=["order_id", "review_score"])
            .groupby("order_id", as_index=False)["review_score"]
            .mean()
        )
    else:
        reviews = pd.DataFrame(columns=["order_id", "review_score"])

    # Deduplicate to one row per (order_id, seller_id) so multi-item orders don't double-count orders
    order_seller = (
        items.groupby(["order_id", "seller_id"], as_index=False)
        .agg(
            shipping_limit_date=("shipping_limit_date", "min"),
            order_item_revenue=("price", "sum"),
            order_freight=("freight_value", "sum"),
        )
        .merge(orders, on="order_id", how="inner")
        .merge(reviews, on="order_id", how="left")
    )

    order_seller["is_delivered"] = (order_seller["order_status"] == "delivered").astype(int)
    order_seller["is_canceled_or_unavail"] = (
        order_seller["order_status"].isin(["canceled", "unavailable"])
    ).astype(int)

    order_seller["lead_time_days"] = (
        order_seller["order_delivered_customer_date"]
        - order_seller["order_purchase_timestamp"]
    ).dt.total_seconds() / 86400.0
    order_seller.loc[order_seller["lead_time_days"] < 0, "lead_time_days"] = np.nan

    order_seller["on_time_delivery"] = np.where(
        (order_seller["is_delivered"] == 1)
        & order_seller["order_delivered_customer_date"].notna()
        & order_seller["order_estimated_delivery_date"].notna(),
        (
            order_seller["order_delivered_customer_date"]
            <= order_seller["order_estimated_delivery_date"]
        ).astype(float),
        np.nan,
    )

    order_seller["dispatch_on_time"] = np.where(
        order_seller["order_delivered_carrier_date"].notna()
        & order_seller["shipping_limit_date"].notna(),
        (
            order_seller["order_delivered_carrier_date"]
            <= order_seller["shipping_limit_date"]
        ).astype(float),
        np.nan,
    )

    agg = (
        order_seller.groupby("seller_id", as_index=False)
        .agg(
            historical_order_volume=("order_id", "nunique"),
            delivered_orders=("is_delivered", "sum"),
            failed_orders=("is_canceled_or_unavail", "sum"),
            on_time_delivery_rate=("on_time_delivery", "mean"),
            dispatch_on_time_rate=("dispatch_on_time", "mean"),
            average_lead_time_days=("lead_time_days", "mean"),
            lead_time_std_days=("lead_time_days", "std"),
            avg_review_score=("review_score", "mean"),
            total_revenue=("order_item_revenue", "sum"),
        )
    )

    df = sellers.merge(agg, on="seller_id", how="left")
    df["historical_order_volume"] = df["historical_order_volume"].fillna(0).astype(int)
    df["delivered_orders"] = df["delivered_orders"].fillna(0).astype(int)
    df["order_fulfilment_rate"] = np.where(
        df["historical_order_volume"] > 0,
        df["delivered_orders"] / df["historical_order_volume"],
        0.0,
    )

    # Neutral fallback for single-order std or missing timestamps
    df["on_time_delivery_rate"] = df["on_time_delivery_rate"].fillna(0.0).clip(0.0, 1.0)
    df["dispatch_on_time_rate"] = df["dispatch_on_time_rate"].fillna(
        df["on_time_delivery_rate"]
    ).clip(0.0, 1.0)
    df["average_lead_time_days"] = df["average_lead_time_days"].fillna(0.0).clip(lower=0.0)
    df["lead_time_std_days"] = df["lead_time_std_days"].fillna(0.0).clip(lower=0.0)
    df["avg_review_score"] = df["avg_review_score"].fillna(3.0).clip(1.0, 5.0)

    df["lead_time_stability"] = 1.0 / (1.0 + df["lead_time_std_days"] / 7.0)
    df["review_quality_norm"] = (df["avg_review_score"] - 1.0) / 4.0

    raw_score = 100.0 * (
        RELIABILITY_WEIGHTS["on_time_delivery_rate"] * df["on_time_delivery_rate"]
        + RELIABILITY_WEIGHTS["order_fulfilment_rate"] * df["order_fulfilment_rate"]
        + RELIABILITY_WEIGHTS["dispatch_on_time_rate"] * df["dispatch_on_time_rate"]
        + RELIABILITY_WEIGHTS["lead_time_stability"] * df["lead_time_stability"]
        + RELIABILITY_WEIGHTS["review_quality_norm"] * df["review_quality_norm"]
    )
    df["supplier_score"] = np.round(raw_score.clip(0.0, 100.0), 2)

    def _risk_and_reasons(row: pd.Series) -> tuple[str, list[str]]:
        reasons: list[str] = []
        if row["on_time_delivery_rate"] < 0.85:
            reasons.append(
                f"Low on-time delivery rate ({row['on_time_delivery_rate']:.1%})"
            )
        if row["dispatch_on_time_rate"] < 0.85:
            reasons.append(
                f"Late carrier handoffs (dispatch on-time {row['dispatch_on_time_rate']:.1%})"
            )
        if row["order_fulfilment_rate"] < 0.95:
            reasons.append(
                f"Incomplete fulfilment rate ({row['order_fulfilment_rate']:.1%})"
            )
        if row["lead_time_std_days"] > 7.0:
            reasons.append(
                f"High lead-time variability (std {row['lead_time_std_days']:.1f} days)"
            )
        if row["avg_review_score"] < 3.5:
            reasons.append(
                f"Below-average customer review score ({row['avg_review_score']:.2f}/5.0)"
            )
        if row["historical_order_volume"] < min_orders_for_low_risk:
            reasons.append(
                f"Low historical sample size ({int(row['historical_order_volume'])} orders)"
            )

        score = float(row["supplier_score"])
        if score >= 80.0 and row["historical_order_volume"] >= min_orders_for_low_risk:
            tier = "LOW"
        elif score >= 60.0:
            tier = "MEDIUM"
        else:
            tier = "HIGH"

        if not reasons:
            reasons.append("Consistent on-time delivery, fulfilment, and lead-time stability")
        return tier, reasons

    parsed = df.apply(_risk_and_reasons, axis=1)
    df["risk_category"] = [p[0] for p in parsed]
    df["risk_factors"] = [p[1] for p in parsed]

    # Save parquet & metadata
    out_parquet = out_dir / "supplier_reliability_scores.parquet"
    df.to_parquet(out_parquet, index=False)

    summary = {
        "total_suppliers_scored": int(len(df)),
        "risk_distribution": {
            str(k): int(v) for k, v in df["risk_category"].value_counts().items()
        },
        "mean_supplier_score": round(float(df["supplier_score"].mean()), 2),
        "median_supplier_score": round(float(df["supplier_score"].median()), 2),
        "weights": RELIABILITY_WEIGHTS,
        "quality_proxy_note": (
            "Olist does not contain factory quality rejection rates or ground-truth "
            "supplier failure labels; customer review_score is used as a transparent "
            "satisfaction proxy and no fabricated failure classifier is trained."
        ),
        "output_parquet": str(out_parquet),
    }
    mod_dir = DEFAULT_PATHS.models_dir / "supplier_reliability"
    mod_dir.mkdir(parents=True, exist_ok=True)
    (mod_dir / "scoring_config.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    logger.info("Computed supplier reliability for %d Olist sellers", len(df))
    return df


def format_supplier_record(row: pd.Series) -> dict[str, Any]:
    """Validate and serialize one supplier reliability record."""
    res = SupplierReliabilityResult(
        supplier_id=str(row["seller_id"]),
        supplier_score=float(row["supplier_score"]),
        risk_category=str(row["risk_category"]),
        on_time_delivery_rate=round(float(row["on_time_delivery_rate"]), 4),
        average_lead_time_days=round(float(row["average_lead_time_days"]), 2),
        lead_time_std_days=round(float(row["lead_time_std_days"]), 2),
        order_fulfilment_rate=round(float(row["order_fulfilment_rate"]), 4),
        historical_order_volume=int(row["historical_order_volume"]),
        risk_factors=list(row["risk_factors"]),
    )
    return res.model_dump()


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    df = compute_supplier_reliability()
    print(df["risk_category"].value_counts())
    print(
        df.sort_values(["historical_order_volume", "supplier_score"], ascending=[False, False])
        .head(5)[
            [
                "seller_id",
                "historical_order_volume",
                "on_time_delivery_rate",
                "order_fulfilment_rate",
                "supplier_score",
                "risk_category",
            ]
        ]
        .to_string(index=False)
    )


if __name__ == "__main__":
    main()
