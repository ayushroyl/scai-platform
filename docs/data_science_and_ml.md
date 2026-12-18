# SCAI Platform — Data Science & Machine Learning Documentation

## 1. Demand Forecasting (`ML_SUPERVISED`)
- **Dataset:** M5 Forecasting (`sales_train_validation.csv`, `calendar.csv`, `sell_prices.csv`) plus operational demand features in `data-science/datasets/custom/custom_demand_features.csv`.
- **Preprocessing & Features:** Chronological panel melting, zero-sales/price-missingness flags, lag and rolling window features (`src/feature_engineering/m5_features.py`) with strict no-future-leakage chronological splitting.
- **Algorithm:** XGBoost Regressor (`data-science/models/demand_forecasting/demand_model.joblib`, version `1.0.0`), served via `DemandForecastPredictor` (`inference/demand_inference.py`) across 7, 14, and 28-day horizons with residual quantile intervals.
- **Verified Benchmark Metrics (`data-science/models/demand_forecasting/model_metadata.json`):**
  - `MAE`: **2.0941**
  - `RMSE`: **4.3207**
  - `WMAPE`: **0.5293**
  - `RMSSE`: **0.7741**
- **Limitations:** Benchmark metrics reflect historical M5 retail series; operational store/SKU forecasts require sufficient historical/operational observations.

## 2. Shipment Delay Prediction (`ML_SUPERVISED`)
- **Datasets:** DataCo Supply Chain Dataset (138,212 train / 34,553 test rows) and Olist Brazilian E-Commerce benchmark (96,470 rows evaluated).
- **Preprocessing & Leakage Prevention:** Uses only pre-dispatch features (`Days for shipment (scheduled)`, `Order Item Quantity`, `Order Item Product Price`, `Order Item Discount Rate`, `Sales`, `Latitude`, `Longitude`, calendar & categorical shipping fields). Post-delivery columns (`Days for shipping (real)`, `actual_delivery_date`, `Delivery Status`) are strictly excluded.
- **Algorithm:** `RandomForestClassifier` (delay probability) + `RandomForestRegressor` (delay duration days) in `data-science/models/shipment_delay/`, served via `ShipmentDelayPredictor` (`inference/shipment_inference.py`).
- **Verified Benchmark Metrics (`data-science/models/shipment_delay/model_metadata.json`):**
  - DataCo `RandomForest` Classifier: `ROC-AUC`: **0.7794**, `F1`: **0.7098**, `Precision`: **0.8952**, `Recall`: **0.5880**.
  - DataCo `RandomForestRegressor` Duration: `MAE`: **0.9598 days**, `RMSE`: **1.2618 days**.
  - Olist Cross-Dataset Benchmark (`XGBoost`, 8.11% late rate): `ROC-AUC`: **0.7087**, `F1`: **0.1691**.
- **Limitations:** Trained on historical e-commerce logistics; does not use live GPS/traffic feeds.

## 3. Supplier Reliability Analysis (`DETERMINISTIC`)
- **Data Source:** Historical Olist orders/sellers (`data-science/inference/supplier_inference.py`, `models/supplier_reliability/scoring_config.json`).
- **Methodology:** Deterministic weighted scoring across on-time delivery rate, delay severity, order volume, and cancellation rate; classifies risk tiers (`LOW`, `MEDIUM`, `HIGH`).
- **Important Distinction:** Historical Olist marketplace sellers are strictly separated from verified operational `PartnerDistributor` records in PostgreSQL/SQLite. Olist sellers are never treated as live SCAI backup suppliers.

## 4. Inventory Optimisation (`DETERMINISTIC`)
- **Implementation:** `data-science/src/inventory_optimisation/` + `backend/app/services/replenishment.py`.
- **Formulas:**
  - `Available Stock = max(0, On-Hand - Reserved - Damaged)`
  - `EOQ = sqrt((2 * Annual Demand * Ordering Cost) / Holding Cost)` (marked unavailable/fallback if unit cost or ordering cost is missing)
  - `Safety Stock = Z * sqrt(LT * sigma_d^2 + d_bar^2 * sigma_LT^2)` (with documented fallback policy when historical variance is unavailable)
  - `ROP = Expected Lead-Time Demand + Safety Stock`
  - ABC/XYZ segmentation by revenue contribution and demand variability.

## 5. Route & Distribution Optimisation (`OPTIMISATION`)
- **Implementation:** `data-science/src/route_optimisation/` using Google OR-Tools Vehicle Routing Problem with Time Windows (VRPTW).
- **Inputs & Constraints:** Vehicle capacities, customer demand, time windows, and distance/duration matrix.
- **Limitations:** Uses Euclidean/Haversine or synthetic road-network distance assumptions; live road-traffic routing is not implemented.

## 6. Anomaly Detection (`ML_UNSUPERVISED`)
- **Implementation:** `data-science/src/anomaly_detection/` (`IsolationForest`, `LocalOutlierFactor`, Modified Z-Score consensus) with saved bundles in `data-science/models/anomaly_detection/`.
- **Domains:** Shipment orders, shipping costs, product demand, and inventory observations.
- **Limitations:** Unsupervised outlier scoring; supervised accuracy is never claimed when ground-truth anomaly labels are absent.
