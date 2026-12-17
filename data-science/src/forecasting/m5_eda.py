"""Exploratory Data Analysis (EDA) for the M5 Forecasting dataset."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from src.common.config import DEFAULT_PATHS
from src.common.utils import get_logger

logger = get_logger(__name__)
sns.set_theme(style="whitegrid", context="notebook")


def generate_m5_eda(
    processed_dir: Path | None = None,
    figures_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate all 9 required M5 EDA charts and compute summary metrics."""
    proc_path = processed_dir or DEFAULT_PATHS.processed_dir
    fig_path = figures_dir or DEFAULT_PATHS.figures_dir
    fig_path.mkdir(parents=True, exist_ok=True)

    daily_agg = pd.read_parquet(proc_path / "m5_eda_daily_agg.parquet")
    item_summary = pd.read_parquet(proc_path / "m5_item_store_summary.parquet")
    recent_panel = pd.read_parquet(
        proc_path / "m5_recent_panel.parquet",
        columns=["sales", "sell_price"],
    )

    daily_agg["date"] = pd.to_datetime(daily_agg["date"])
    stats: dict[str, Any] = {"charts": []}

    # 1. Overall daily sales trend
    daily_total = daily_agg.groupby("date", as_index=False)["total_sales"].sum().sort_values("date")
    daily_total["rolling_30d"] = daily_total["total_sales"].rolling(30, min_periods=1).mean()
    fig, ax = plt.subplots(figsize=(12, 4.8))
    ax.plot(daily_total["date"], daily_total["total_sales"], alpha=0.35, linewidth=0.9, label="Daily Total Sales")
    ax.plot(daily_total["date"], daily_total["rolling_30d"], color="#1f4e79", linewidth=2.0, label="30-Day Moving Average")
    ax.set_title("1. Overall Daily Sales Trend Across All 10 Stores")
    ax.set_xlabel("Date")
    ax.set_ylabel("Units Sold")
    ax.legend()
    fig.tight_layout()
    p1 = fig_path / "eda_01_daily_sales_trend.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    stats["daily_sales_min"] = int(daily_total["total_sales"].min())
    stats["daily_sales_max"] = int(daily_total["total_sales"].max())
    stats["daily_sales_mean"] = round(float(daily_total["total_sales"].mean()), 2)
    stats["charts"].append(str(p1))

    # 2. Weekly sales patterns (day of week)
    weekday_order = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    daily_by_date_wday = (
        daily_agg.groupby(["date", "weekday"], observed=True, as_index=False)["total_sales"].sum()
    )
    weekly = (
        daily_by_date_wday.groupby("weekday", observed=True)["total_sales"]
        .mean()
        .reindex(weekday_order)
        .reset_index()
    )
    fig, ax = plt.subplots(figsize=(9, 4.5))
    sns.barplot(data=weekly, x="weekday", y="total_sales", hue="weekday", palette="Blues_d", legend=False, ax=ax)
    ax.set_title("2. Average Total Daily Sales by Day of Week")
    ax.set_xlabel("Weekday")
    ax.set_ylabel("Average Units Sold per Day")
    plt.xticks(rotation=20)
    fig.tight_layout()
    p2 = fig_path / "eda_02_weekly_patterns.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    stats["top_weekday"] = str(weekly.sort_values("total_sales", ascending=False).iloc[0]["weekday"])
    stats["charts"].append(str(p2))

    # 3. Monthly and seasonal sales patterns
    monthly = (
        daily_agg.groupby(["year", "month"], observed=True, as_index=False)["total_sales"]
        .sum()
    )
    monthly_avg = monthly.groupby("month", as_index=False)["total_sales"].mean()
    fig, ax = plt.subplots(figsize=(10, 4.5))
    sns.lineplot(data=monthly_avg, x="month", y="total_sales", marker="o", linewidth=2.2, color="#2a7b88", ax=ax)
    ax.set_xticks(range(1, 13))
    ax.set_title("3. Average Monthly Total Sales (Seasonal Pattern)")
    ax.set_xlabel("Month (1 = Jan, 12 = Dec)")
    ax.set_ylabel("Average Monthly Units Sold")
    fig.tight_layout()
    p3 = fig_path / "eda_03_monthly_seasonal_patterns.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    stats["peak_month"] = int(monthly_avg.sort_values("total_sales", ascending=False).iloc[0]["month"])
    stats["charts"].append(str(p3))

    # 4. Sales by product category
    cat_sales = (
        daily_agg.groupby("cat_id", observed=True, as_index=False)["total_sales"]
        .sum()
        .sort_values("total_sales", ascending=False)
    )
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    sns.barplot(data=cat_sales, x="cat_id", y="total_sales", hue="cat_id", palette="viridis", legend=False, ax=ax)
    ax.set_title("4. Total Units Sold by Product Category")
    ax.set_xlabel("Category")
    ax.set_ylabel("Total Units Sold")
    fig.tight_layout()
    p4 = fig_path / "eda_04_sales_by_category.png"
    fig.savefig(p4, dpi=150)
    plt.close(fig)
    stats["category_totals"] = {
        str(r["cat_id"]): int(r["total_sales"]) for _, r in cat_sales.iterrows()
    }
    stats["charts"].append(str(p4))

    # 5. Sales by store
    store_sales = (
        daily_agg.groupby("store_id", observed=True, as_index=False)["total_sales"]
        .sum()
        .sort_values("total_sales", ascending=False)
    )
    fig, ax = plt.subplots(figsize=(9.5, 4.5))
    sns.barplot(data=store_sales, x="store_id", y="total_sales", hue="store_id", palette="mako", legend=False, ax=ax)
    ax.set_title("5. Total Units Sold by Store")
    ax.set_xlabel("Store ID")
    ax.set_ylabel("Total Units Sold")
    fig.tight_layout()
    p5 = fig_path / "eda_05_sales_by_store.png"
    fig.savefig(p5, dpi=150)
    plt.close(fig)
    stats["top_store"] = str(store_sales.iloc[0]["store_id"])
    stats["lowest_store"] = str(store_sales.iloc[-1]["store_id"])
    stats["charts"].append(str(p5))

    # 6. Top-selling products
    top_items = (
        item_summary.groupby("item_id", observed=True, as_index=False)["total_sales"]
        .sum()
        .sort_values("total_sales", ascending=False)
        .head(15)
    )
    fig, ax = plt.subplots(figsize=(10, 5.2))
    sns.barplot(data=top_items, y="item_id", x="total_sales", hue="item_id", palette="rocket", legend=False, ax=ax)
    ax.set_title("6. Top 15 Best-Selling Products Across All Stores")
    ax.set_xlabel("Total Units Sold")
    ax.set_ylabel("Item ID")
    fig.tight_layout()
    p6 = fig_path / "eda_06_top_selling_products.png"
    fig.savefig(p6, dpi=150)
    plt.close(fig)
    stats["top_item"] = str(top_items.iloc[0]["item_id"])
    stats["top_item_units"] = int(top_items.iloc[0]["total_sales"])
    stats["charts"].append(str(p6))

    # 7. Zero-sales frequency
    fig, ax = plt.subplots(figsize=(9, 4.5))
    sns.histplot(item_summary["zero_sales_rate"], bins=30, kde=True, color="#d95f02", ax=ax)
    ax.set_title("7. Distribution of Zero-Sales Day Ratio Across 30,490 Item-Store Series")
    ax.set_xlabel("Fraction of Days with Zero Sales")
    ax.set_ylabel("Number of Item-Store Series")
    fig.tight_layout()
    p7 = fig_path / "eda_07_zero_sales_frequency.png"
    fig.savefig(p7, dpi=150)
    plt.close(fig)
    stats["median_series_zero_rate"] = round(float(item_summary["zero_sales_rate"].median()), 4)
    stats["charts"].append(str(p7))

    # 8. Price versus sales patterns (from recent active assortment sample)
    active_recent = recent_panel[recent_panel["sell_price"].notna()].copy()
    active_recent["price_bin"] = pd.qcut(active_recent["sell_price"], q=10, duplicates="drop")
    price_sales = (
        active_recent.groupby("price_bin", observed=True, as_index=False)
        .agg(mean_sales=("sales", "mean"), median_price=("sell_price", "median"))
    )
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(price_sales["median_price"], price_sales["mean_sales"], marker="o", linewidth=2.0, color="#7570b3")
    ax.set_title("8. Average Daily Sales vs. Selling Price Deciles (Recent 420-Day Window)")
    ax.set_xlabel("Median Selling Price ($)")
    ax.set_ylabel("Mean Daily Units Sold")
    fig.tight_layout()
    p8 = fig_path / "eda_08_price_vs_sales.png"
    fig.savefig(p8, dpi=150)
    plt.close(fig)
    stats["charts"].append(str(p8))

    # 9. Holiday/Event and SNAP effects
    daily_event = (
        daily_agg.groupby(["date", "has_event"], observed=True, as_index=False)["total_sales"]
        .sum()
    )
    event_summary = daily_event.groupby("has_event", as_index=False)["total_sales"].mean()
    event_summary["label"] = event_summary["has_event"].map({0: "Regular Day", 1: "Holiday / Special Event"})

    snap_summary = (
        daily_agg.groupby(["date", "store_id", "snap"], observed=True, as_index=False)["total_sales"]
        .sum()
        .groupby("snap", as_index=False)["total_sales"]
        .mean()
    )
    snap_summary["label"] = snap_summary["snap"].map({0: "Non-SNAP Day", 1: "SNAP Benefit Day"})

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    sns.barplot(data=event_summary, x="label", y="total_sales", hue="label", palette="Set2", legend=False, ax=axes[0])
    axes[0].set_title("Event vs. Regular Day Avg Total Sales")
    axes[0].set_xlabel("")
    axes[0].set_ylabel("Avg Daily Units (All Stores)")

    sns.barplot(data=snap_summary, x="label", y="total_sales", hue="label", palette="Set1", legend=False, ax=axes[1])
    axes[1].set_title("SNAP vs. Non-SNAP Avg Store Daily Sales")
    axes[1].set_xlabel("")
    axes[1].set_ylabel("Avg Daily Units per Store")

    fig.suptitle("9. Holiday/Event and SNAP Effects on Daily Demand", y=1.02)
    fig.tight_layout()
    p9 = fig_path / "eda_09_holiday_event_effects.png"
    fig.savefig(p9, dpi=150, bbox_inches="tight")
    plt.close(fig)

    stats["avg_sales_regular_day"] = round(float(event_summary.loc[event_summary["has_event"] == 0, "total_sales"].iloc[0]), 2)
    stats["avg_sales_event_day"] = round(float(event_summary.loc[event_summary["has_event"] == 1, "total_sales"].iloc[0]), 2)
    stats["avg_store_sales_non_snap"] = round(float(snap_summary.loc[snap_summary["snap"] == 0, "total_sales"].iloc[0]), 2)
    stats["avg_store_sales_snap"] = round(float(snap_summary.loc[snap_summary["snap"] == 1, "total_sales"].iloc[0]), 2)
    stats["charts"].append(str(p9))

    out_json = DEFAULT_PATHS.docs_dir / "eda_summary.json"
    out_json.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    logger.info("Generated 9 EDA plots in %s", fig_path)
    return stats


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    stats = generate_m5_eda()
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
