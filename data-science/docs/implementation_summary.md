# Project Implementation Summary — Data Science & ML Module (`feature/data-science`)

This document records everything completed, tested, debugged, and verified for **Member 2 (Data Science & Machine Learning Engineer)** on the **Agentic AI-Based Predictive Supply Chain Intelligence and Resilience Platform** (`scai-platform`).

---

## 1. Repository & Environment Setup
- **Repository:** `https://github.com/ayushroyl/scai-platform` cloned locally into `scai-platform/`.
- **Branching:** Created `feature/data-science` from `origin/main` (`33abd54`). `main` was never modified, and nothing has been pushed to GitHub without explicit approval.
- **Virtual Environment:** Created `scai-platform/data-science/.venv/` (ignored by `.gitignore`) with all dependencies from `requirements.txt` (`numpy 2.5.5`, `pandas 2.3.3`, `pyarrow 26.0.1`, `scikit-learn 1.10.0`, `xgboost 3.4.1`, `ortools 9.15.6755`, `pydantic 2.14.4`, `pytest 9.2.0`, `nbformat 5.11.1`).

---

## 2. Datasets Verified & Used
1. **M5 Forecasting (`datasets/m5-forecasting-accuracy/`):**
   - `calendar.csv` (`1,969 × 14`, `2011-01-29` to `2016-06-19`), `sell_prices.csv` (`6,841,121 × 4`), `sales_train_validation.csv` (`30,490 × 1,919`), `sales_train_evaluation.csv` (`30,490 × 1,947`), and `sample_submission.csv`.
   - `3,049` products × `10` stores (`30,490` series) across `3` states (`CA`, `TX`, `WI`), `3` categories (`FOODS`, `HOBBIES`, `HOUSEHOLD`), and `7` departments. Overall zero-sales rate: `68.00%`.
2. **DataCo Smart Supply Chain (`datasets/DataCoSupplyChainDataset.csv/`):**
   - `180,519` rows, `53` columns (`172,765` active shipments after removing `7,754` canceled shipments).
3. **Olist Brazilian E-Commerce (`datasets/olist_customers_dataset.csv/`):**
   - Full 9-table dataset (`99,441` orders, `112,650` order items, `3,095` sellers, `104,719` reviews, products, customers, payments, geolocation, category translation).
4. **Synthetic Datasets (`datasets/synthetic/`):**
   - Clearly separated and flagged (`is_synthetic_stock=True` in `synthetic_inventory_levels.csv`; `is_synthetic_routing_data=True` in `synthetic_routing_scenario.json`) because M5 lacks live warehouse stock and no live GPS road matrix exists.

---

## 3. Modules Implemented & Verified

### Module 1: Demand Forecasting (M5 — Priority 1)
- **Preprocessing (`src/preprocessing/m5_preprocessor.py`):** Store-by-store wide-to-long melt (`59,181,090` total rows) with validated `calendar.csv` and `sell_prices.csv` joins (zero row duplication). Pre-launch missing prices (`20.78%`) are flagged (`price_missing=1`) rather than backfilled from future weeks.
- **EDA (`src/forecasting/m5_eda.py`):** Generated 9 PNG charts (`docs/figures/eda_01_*.png` to `eda_09_*.png`) and beginner-friendly explanations in `docs/eda_insights.md`. Key insights: Saturday is the peak weekday, August (Month 8) is the peak month, `FOODS` accounts for `45.9M` of `66.9M` units, `FOODS_3_090` is the top SKU (`1,017,916` units), and SNAP days lift average store sales by `+12.7%` (`3,309.41` → `3,729.96`).
- **Feature Engineering (`src/feature_engineering/m5_features.py`):** 23 strictly causal features using `sales.shift(1)` for lags (`1, 7, 14, 28`) and rolling windows (`7, 14, 28`), calendar/holiday/SNAP flags, forward-filled prices, and unseen-safe (`-1`) category codes.
- **Training & Evaluation (`src/forecasting/train_demand.py`):** Chronological split on `2,940` stratified series (`1,068,854` train rows `d_1550..d_1913`; `82,320` recursive validation rows `d_1914..d_1941`):
  - `Naive` (28d): MAE `2.8255`, RMSE `5.8334`, WMAPE `0.7142`, RMSSE `0.9977`
  - `SeasonalNaive7` (28d): MAE `2.5564`, RMSE `5.3306`, WMAPE `0.6462`, RMSSE `0.9867`
  - `MovingAverage28` (28d): MAE `2.2021`, RMSE `4.6491`, WMAPE `0.5566`, RMSSE `0.7845`
  - `RandomForest` (28d): MAE `2.1305`, RMSE `4.3553`, WMAPE `0.5385`, RMSSE `0.7762`
  - **`XGBoost` (28d, Selected Winner):** MAE **`2.0941`**, RMSE **`4.3207`**, WMAPE **`0.5293`**, RMSSE **`0.7741`**
- **Inference (`inference/demand_inference.py`):** Generates 7-, 14-, and 28-day forecasts with empirically calibrated 80% validation residual quantiles (`q10 = -2.7455`, `q90 = 3.259`).

### Module 2: Shipment Delay Prediction (`src/shipment_prediction/train_shipment.py`)
- **Chronological DataCo Split:** `138,212` train / `34,553` test rows using pre-delivery features only.
- **Classification:** `LogisticRegression` (`ROC-AUC 0.7481`, `F1 0.6837`), **`RandomForest`** (`ROC-AUC 0.7794`, `F1 0.7098`, `Precision 0.8952`, `Recall 0.5880`), `XGBoost` (`ROC-AUC 0.7792`, `F1 0.7109`).
- **Duration Regression (Days):** `Ridge` (`MAE 1.0098`), **`RandomForestRegressor`** (`MAE 0.9598`, `RMSE 1.2618`), `XGBRegressor` (`MAE 0.9791`).
- **Olist Benchmark (`96,470` delivered orders, `8.11%` late):** `XGBClassifier` `ROC-AUC 0.7087`.

### Module 3: Supplier Reliability Analysis (`src/supplier_analysis/supplier_scoring.py`)
- Scored all `3,095` Olist sellers using transparent weighted KPIs (`on_time_delivery_rate`, `order_fulfilment_rate`, `dispatch_on_time_rate`, `lead_time_stability`, `review_quality_norm`).
- Distribution: `1,582 LOW`, `1,303 MEDIUM`, `210 HIGH` risk. Explicitly notes Olist lacks supplier failure labels, so no fabricated failure classifier is claimed.

### Module 4: Inventory Optimisation (`src/inventory_optimisation/inventory_engine.py`)
- Computed EOQ, Safety Stock (95% service level), Reorder Point, ABC/XYZ segmentation, and stockout risk across `500` top M5 SKUs paired with synthetic stock levels (`223 A / 147 B / 130 C`; `119 X / 263 Y / 118 Z`; `132 HIGH` stockout risk; `181` SKUs needing reorder).

### Module 5: Route & Distribution Optimisation (`src/route_optimisation/vrp_solver.py`)
- Google OR-Tools CVRP with Time Windows (`15` synthetic hubs, `4` vehicles, capacity `130`) reduced total distance from `784.79 km` (sequential baseline) to `436.89 km` (`44.33%` distance reduction, `$643.62` saved).

### Module 6: Anomaly Detection (`src/anomaly_detection/anomaly_detector.py`)
- Multi-detector consensus ($\ge 2$ of `IsolationForest`, `LocalOutlierFactor`, `Modified Z-Score`) flagged `571` statistical outliers (`22` DataCo shipments, `302` Olist freight costs, `230` M5 store-department demand days, `17` synthetic inventory items) for operational review.

---

## 4. Key Bugs & Engineering Issues Caught and Fixed
1. **M5 Aggregation Speedup:** Replaced Python lambdas in `groupby().agg()` with vectorized `int8` helper columns so all 10 stores (`59.18M` rows) completed cleanly.
2. **PyArrow Memory Optimization:** Fixed `_ArrayMemoryError` when reading `12.8M`-row `m5_recent_panel.parquet` by pushing column projection and ID filtering into PyArrow C++ (`pyarrow.parquet` + `pyarrow.compute`) before `.to_pandas()`.
3. **DataCo Target Leakage Removal:** Discovered `(shipping date (DateOrders) - order date (DateOrders))` had `0.9974` correlation with `Days for shipping (real)`; excluded it alongside `Delivery Status` and `Late_delivery_risk` from input features.
4. **ABC Pareto Boundary Fix:** Fixed `assign_abc_xyz` to use previous cumulative revenue share (`shift(1, fill_value=0.0)`) so a dominant top SKU (>80% revenue) is properly classified as `"A"`.
5. **Test Isolation:** Added `save_files=False` and `save_report=False` options to VRP solver calls so `pytest` does not overwrite benchmark reports.
6. **Virtual Environment Pickle Compatibility:** Retrained all `.joblib` models inside `.venv` (`scikit-learn 1.10.0`) after hitting an `AttributeError` (`_RemainderColsList`) from loading `scikit-learn 1.5.2` pickles across versions.

---

## 5. Verification & Integration Status
- **Unit Tests:** `17 passed` in `.venv` (`python -m pytest tests -v`).
- **Live Inference:** `predict_demand`, `predict_shipment_delay`, and `SupplierReliabilityService` all verified inside `.venv` with zero errors or warnings.
- **Notebooks:** 9 structured notebooks created in `notebooks/01_*.ipynb` .. `09_*.ipynb`.
- **Integration Contracts:** Full Python entrypoints and Pydantic JSON schemas documented in `docs/integration_contracts.md`.
