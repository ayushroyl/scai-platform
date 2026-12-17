# Evaluation Report

## 1. Demand Forecasting (M5 Chronological Validation: `d_1914..d_1941`)

| Model | Horizon (Days) | Train Time (s) | MAE | RMSE | WMAPE | RMSSE |
|---|---:|---:|---:|---:|---:|---:|
| Naive | 7 | 2.27 | 2.6697 | 5.3338 | 0.7128 | 0.9052 |
| SeasonalNaive7 | 7 | 2.27 | 2.4127 | 4.8549 | 0.6442 | 0.9071 |
| MovingAverage28 | 7 | 2.27 | 2.1011 | 4.2320 | 0.5610 | 0.7039 |
| RandomForest | 7 | 60.27 | 1.9611 | 3.8256 | 0.5236 | 0.6926 |
| **XGBoost** | **7** | **13.68** | **1.9310** | **3.8092** | **0.5155** | **0.6852** |
| Naive | 14 | 2.27 | 2.7736 | 5.7335 | 0.7053 | 0.9630 |
| SeasonalNaive7 | 14 | 2.27 | 2.5148 | 5.2579 | 0.6395 | 0.9572 |
| MovingAverage28 | 14 | 2.27 | 2.1765 | 4.6431 | 0.5535 | 0.7539 |
| RandomForest | 14 | 60.27 | 2.0911 | 4.3081 | 0.5317 | 0.7479 |
| **XGBoost** | **14** | **13.68** | **2.0548** | **4.2554** | **0.5225** | **0.7422** |
| Naive | 28 | 2.27 | 2.8255 | 5.8334 | 0.7142 | 0.9977 |
| SeasonalNaive7 | 28 | 2.27 | 2.5564 | 5.3306 | 0.6462 | 0.9867 |
| MovingAverage28 | 28 | 2.27 | 2.2021 | 4.6491 | 0.5566 | 0.7845 |
| RandomForest | 28 | 60.27 | 2.1305 | 4.3553 | 0.5385 | 0.7762 |
| **XGBoost** | **28** | **13.68** | **2.0918** | **4.3231** | **0.5288** | **0.7737** |

**Selection Decision:** `XGBoost` achieved the best validation score across every metric and every horizon (`7d`, `14d`, `28d`) while training 4.4x faster than `RandomForest`.

---

## 2. Shipment Delay Prediction (DataCo Chronological Split: `138,212` train / `34,553` test)

### Delay Classification
| Model | Train Time (s) | Precision | Recall | F1-Score | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| LogisticRegression | 1.20 | 0.8897 | 0.5552 | 0.6837 | 0.7481 |
| RandomForest | 17.67 | 0.8952 | 0.5880 | 0.7098 | 0.7794 |
| **XGBoost** | **6.00** | **0.8804** | **0.5960** | **0.7108** | **0.7794** |

### Delay Duration Regression (Days)
| Model | Train Time (s) | MAE (days) | RMSE (days) |
|---|---:|---:|---:|
| Ridge | 2.27 | 1.0098 | 1.2835 |
| **RandomForestRegressor** | **87.24** | **0.9598** | **1.2618** |
| XGBRegressor | 12.11 | 0.9789 | 1.2662 |

*(Secondary Olist benchmark across `96,470` delivered orders with `8.11%` late rate: `XGBClassifier` `ROC-AUC = 0.6954`.)*

---

## 3. Supplier Reliability, Inventory, Routing & Anomaly Outcomes
- **Supplier Reliability (`3,095` Olist sellers):** `1,582 LOW` risk, `1,303 MEDIUM` risk, `210 HIGH` risk.
- **Inventory Optimisation (`500` top M5 SKUs + synthetic stock):** ABC (`223 A`, `147 B`, `130 C`), XYZ (`119 X`, `263 Y`, `118 Z`), Stockout Risk (`334 LOW`, `34 MEDIUM`, `132 HIGH`), `181` items flagged for reorder.
- **OR-Tools VRP (`15` synthetic delivery hubs, 4 vehicles, capacity 130, time windows):** Reduced route distance from `784.79 km` (sequential baseline) to `436.89 km` (`44.33%` reduction, `347.90 km` and `$643.62` saved).
- **Anomaly Detection (Consensus $\ge 2$ of 3 detectors):**
  - DataCo Shipments (`15,000` sampled): `22` anomalies flagged.
  - Olist Freight Costs (`15,000` sampled): `302` anomalies flagged.
  - M5 Product Demand (`15,000` store-dept-days): `230` anomalies flagged.
  - Synthetic Inventory (`500` SKUs): `17` anomalies flagged.
