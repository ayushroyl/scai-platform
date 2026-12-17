# Model Documentation

## 1. Demand Forecasting (`src/forecasting/train_demand.py`)
- **Dataset & Window:** M5 `sales_train_evaluation.csv` (`2,940` stratified item-store series across all 10 stores and 7 departments). Chronological split: training on `d_1550..d_1913` (`1,068,854` rows), validation on `d_1914..d_1941` (`82,320` rows, 28 days) using recursive multi-step forecasting from origin `d_1913`.
- **Features (`23` strictly causal features):**
  - Calendar: `day_of_week`, `day_of_month`, `month`, `year`, `is_weekend`, `is_holiday`, state-aligned `snap`.
  - Lags & Rolling Stats (computed exclusively on `sales.shift(1)`): `lag_1`, `lag_7`, `lag_14`, `lag_28`, `rolling_mean_7`, `rolling_mean_14`, `rolling_mean_28`, `rolling_std_7`, `rolling_std_28`.
  - Price: forward-filled `sell_price`, `price_change`.
  - Hierarchy IDs: `store_code`, `cat_code`, `dept_code`, `state_code`, `item_code` (with `-1` unseen fallback).
- **Selected Model:** `XGBRegressor` (`n_estimators=220`, `max_depth=7`, `learning_rate=0.06`, `tree_method="hist"`, `seed=42`).
- **Prediction Intervals:** Calibrated empirically from validation residuals (`q10 = -2.7356`, `q90 = 3.2871`, clipped at `>= 0.0`), explicitly labelled `empirical_validation_residual_quantiles_80pct`.
- **Artifacts (`models/demand_forecasting/`):** `demand_model.joblib`, `feature_list.json`, `category_maps.json`, `residual_quantiles.json`, `validation_metrics.json`, `training_config.json`, `model_metadata.json`.

## 2. Shipment Delay Prediction (`src/shipment_prediction/train_shipment.py`)
- **Dataset & Split:** DataCo (`172,765` active shipments after removing `7,754` canceled rows), sorted chronologically by `order date (DateOrders)`: `138,212` train rows (80%), `34,553` test rows (20%).
- **Leakage Prevention:** `shipping date (DateOrders)` (`0.9974` correlation with real shipping days), `Days for shipping (real)`, `Delivery Status`, `Order Status`, and `Late_delivery_risk` are excluded from inputs.
- **Selected Models:**
  - Binary Delay Classifier (`is_delayed = delay_days > 0`): `XGBClassifier` (`ROC-AUC = 0.7794`, `F1 = 0.7108`).
  - Delay Duration Regressor (`delay_days = real - scheduled`): `RandomForestRegressor` (`MAE = 0.9598` days, `RMSE = 1.2618` days).
- **Top Drivers:** `Shipping Mode` (`Standard Class`, `First Class`, `Same Day`, `Second Class`) and `Days for shipment (scheduled)`.
- **Secondary Olist Benchmark:** Evaluated on `96,470` Olist delivered orders (`8.11%` late rate), achieving `ROC-AUC = 0.6954` with pre-delivery features only.

## 3. Supplier Reliability Analysis (`src/supplier_analysis/supplier_scoring.py`)
- **Scope:** All `3,095` sellers in Olist (`olist_sellers_dataset.csv`, `olist_order_items_dataset.csv`, `olist_orders_dataset.csv`, `olist_order_reviews_dataset.csv`).
- **Transparent Weighted Score (0–100):**
  - `0.35 * on_time_delivery_rate` + `0.25 * order_fulfilment_rate` + `0.20 * dispatch_on_time_rate` + `0.10 * lead_time_stability` + `0.10 * review_quality_norm`.
- **Risk Tiers:** `LOW` (`score >= 80` and `>= 5` orders), `MEDIUM` (`60 <= score < 80`), `HIGH` (`score < 60` or low-volume penalty).
- **Important Caveat:** Olist has no ground-truth supplier bankruptcy/failure label, so no failure classifier is trained; `review_score` serves strictly as a customer satisfaction proxy.

## 4. Inventory Optimisation (`src/inventory_optimisation/inventory_engine.py`)
- **Formulas:**
  - $\text{EOQ} = \sqrt{\frac{2 \cdot D \cdot S}{H}}$ (with $H = h \cdot c$, $S = 50$, $h = 0.20$).
  - $\text{SS} = z_{0.95} \cdot \sqrt{L \cdot \sigma_d^2 + \bar{d}^2 \cdot \sigma_L^2}$.
  - $\text{ROP} = \bar{d} \cdot L + \text{SS}$.
  - Stockout Risk: $P(\text{Demand}_L > I_0) = 1 - \Phi\left(\frac{I_0 - \bar{d}L}{\sqrt{L\sigma_d^2 + \bar{d}^2\sigma_L^2}}\right)$.
- **ABC/XYZ Segmentation:** Revenue Pareto (`A < 80%`, `B < 95%`, `C >= 95%`) crossed with demand coefficient of variation (`X <= 0.5`, `Y <= 1.0`, `Z > 1.0`).

## 5. Route Optimisation (`src/route_optimisation/vrp_solver.py`)
- **Solver:** Google OR-Tools (`PATH_CHEAPEST_ARC` + `GUIDED_LOCAL_SEARCH`) solving Capacitated VRP with optional Time Windows (VRPTW).
- **Routing Inputs:** Synthetic warehouse-to-store coordinates with `1.30x` Haversine road-circuity distance approximation.

## 6. Anomaly Detection (`src/anomaly_detection/anomaly_detector.py`)
- **Ensemble Consensus:** Flags an entity when at least 2 of 3 detectors agree: `IsolationForest`, `LocalOutlierFactor`, and MAD-based `Modified Z-Score` ($|z| \ge 3.5$).
- **Policy:** Flagged anomalies indicate statistical outliers for human/agent review—not confirmed fraud or disruption.
