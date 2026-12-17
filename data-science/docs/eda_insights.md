# M5 Forecasting Exploratory Data Analysis (EDA)

All 9 charts below were generated from the preprocessed M5 evaluation dataset (`1,941` days across `30,490` item-store series, `66,927,173` total units sold).

---

## 1. Overall Daily Sales Trend
![Overall Daily Sales Trend](figures/eda_01_daily_sales_trend.png)
**Explanation:** Daily total unit sales across all 10 Walmart stores average `34,480.77` units/day (peaking at `59,921`), with a steady upward trend over 2011–2016 and sharp single-day drops on December 25 (minimum `11` units when stores close for Christmas).

## 2. Weekly Sales Patterns
![Weekly Sales Patterns](figures/eda_02_weekly_patterns.png)
**Explanation:** Retail demand shows strong weekly periodicity: sales surge on Friday, **Saturday** (highest average weekday), and Sunday, then dip mid-week (Tuesday–Thursday). This justifies including `day_of_week`, `is_weekend`, and `lag_7` features.

## 3. Monthly and Seasonal Sales Patterns
![Monthly and Seasonal Sales Patterns](figures/eda_03_monthly_seasonal_patterns.png)
**Explanation:** Demand builds through spring and peaks in late summer (**Month 8 / August**), before moderating in autumn and winter. Monthly calendar features help tree models capture seasonal swings.

## 4. Sales by Product Category
![Sales by Product Category](figures/eda_04_sales_by_category.png)
**Explanation:** **FOODS** dominates total volume (`45,922,427` units, ~68.6% of all units sold), followed by **HOUSEHOLD** (`14,764,090` units) and **HOBBIES** (`6,240,656` units).

## 5. Sales by Store
![Sales by Store](figures/eda_05_sales_by_store.png)
**Explanation:** Store throughput varies substantially across the 10 locations: **CA_3** is the highest-volume store while **CA_4** is the lowest-volume store, motivating store-level identifiers and per-store inventory policies.

## 6. Top-Selling Products
![Top-Selling Products](figures/eda_06_top_selling_products.png)
**Explanation:** High-velocity staple items—led by **`FOODS_3_090`** (`1,017,916` units sold)—account for a disproportionate share of daily replenishment volume and naturally fall into ABC Class A.

## 7. Zero-Sales Frequency
![Zero-Sales Frequency](figures/eda_07_zero_sales_frequency.png)
**Explanation:** Retail SKU demand is highly intermittent: across the `30,490` item-store series, the median fraction of zero-sales days is **`73.31%`** (`68.00%` overall cell sparsity). This explains why moving averages and tree models on lag windows outperform naive 1-day persistence.

## 8. Price vs. Sales Patterns
![Price vs Sales](figures/eda_08_price_vs_sales.png)
**Explanation:** Grouping active assortment days into selling-price deciles shows clear price elasticity: lower-priced everyday items turn over many more units per day than higher-priced discretionary items.

## 9. Holiday, Event, and SNAP Effects
![Holiday and SNAP Effects](figures/eda_09_holiday_event_effects.png)
**Explanation:** State-specific **SNAP** nutrition-assistance days lift average store volume from `3,309.41` to `3,729.96` units/day (`+12.7%`). Conversely, major event/holiday days average `33,029.91` units vs. `34,609.34` on regular days due to holiday closures (Christmas/Thanksgiving).
