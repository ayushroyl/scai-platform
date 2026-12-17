# Supply Chain AI Platform — Data Science & ML Module (`data-science/`)

## 1. Module Overview
This directory contains the complete Data Science, Machine Learning, and Operations Research subsystem for the **Agentic AI-Based Predictive Supply Chain Intelligence and Resilience Platform** (`scai-platform`), covering six production-structured modules:
1. **Demand Forecasting** (M5 Forecasting dataset — highest-priority module)
2. **Shipment Delay Prediction** (DataCo + Olist benchmark)
3. **Supplier Reliability Analysis** (Olist sellers, orders, reviews)
4. **Inventory Optimisation** (EOQ, Safety Stock, ROP, ABC/XYZ, Stockout Risk)
5. **Route & Distribution Optimisation** (Google OR-Tools CVRP / VRPTW)
6. **Supply Chain Anomaly Detection** (Isolation Forest, Local Outlier Factor, Robust Z-Score)

---

## 2. Dataset Sources & Licensing
- **M5 Forecasting (`m5-forecasting-accuracy`):** [Kaggle Competition](https://www.kaggle.com/competitions/m5-forecasting-accuracy/data). Retail unit sales across 10 Walmart stores (CA, TX, WI). Competition/academic research terms.
- **DataCo Smart Supply Chain (`DataCoSupplyChainDataset.csv`):** [Kaggle Dataset](https://www.kaggle.com/datasets/shashwatwork/dataco-smart-supply-chain-for-big-data-analysis). Public supply chain dataset (`CC0`).
- **Olist Brazilian E-Commerce:** [Kaggle Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). `CC BY-NC-SA 4.0` attribution to Olist Store.
- **Synthetic Data Policy:** Real historical records are never fabricated. Where live operational attributes do not exist in public datasets (e.g., warehouse stock on hand for M5, GPS vehicle distance matrices for VRP), clearly separated synthetic files are saved under `datasets/synthetic/` with explicit `is_synthetic_* = True` flags.

---

## 3. Dataset Download & Path Configuration
Place raw datasets under `data-science/datasets/raw/{m5,dataco,olist}/` or set environment variables (`M5_DATA_DIR`, `DATACO_DATA_DIR`, `OLIST_DATA_DIR`, or `SCAI_DATA_DIR`). By default, `src/common/config.py` also auto-discovers the workspace-level `datasets/` directory. Raw CSVs, processed Parquet files, and `.joblib` binaries are excluded from Git via `.gitignore`.

---

## 4. Folder Structure
```text
data-science/
├── README.md
├── requirements.txt
├── .gitignore
├── datasets/
│   ├── raw/                  # Uncommitted raw CSVs (m5/, dataco/, olist/)
│   ├── processed/            # Uncommitted Parquet outputs
│   └── synthetic/            # Clearly labelled synthetic inventory & routing files
├── notebooks/                # 01_m5_data_inspection.ipynb .. 09_anomaly_detection.ipynb
├── src/
│   ├── common/               # Config, logging, seeds, Pydantic schemas
│   ├── preprocessing/        # M5 inspection & memory-efficient melt/join
│   ├── feature_engineering/  # Leak-free lags, rolling stats, calendar & price features
│   ├── forecasting/          # M5 EDA charts + Baseline/RF/XGBoost training
│   ├── shipment_prediction/  # DataCo/Olist delay classification & duration regression
│   ├── supplier_analysis/    # Olist multi-factor supplier reliability scoring
│   ├── inventory_optimisation/
│   ├── route_optimisation/
│   └── anomaly_detection/
├── models/                   # Saved artifacts, feature lists, metadata & metrics JSONs
├── inference/                # demand_inference.py, shipment_inference.py, supplier_inference.py
├── evaluation/               # MAE/RMSE/WMAPE/RMSSE, classification & comparison tools
├── tests/                    # Pytest suite (leakage, edge cases, schemas, optimisation)
└── docs/                     # Dataset, model, evaluation, EDA & integration docs
```

---

## 5. Environment Setup & Installation
```bash
cd scai-platform/data-science
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## 6. Running Pipelines End to End
```bash
# Phase 2: Inspect & preprocess M5 (wide-to-long, store-partitioned Parquet)
python -m src.preprocessing.m5_inspection
python -m src.preprocessing.m5_preprocessor

# Phase 3–5: M5 EDA (9 charts) + Demand Forecasting (Baselines, RF, XGBoost)
python -m src.forecasting.m5_eda
python -m src.forecasting.train_demand

# Phase 6–10: Shipment Delay, Supplier Reliability, Inventory, Routing, Anomalies
python -m src.shipment_prediction.train_shipment
python -m src.supplier_analysis.supplier_scoring
python -m src.inventory_optimisation.inventory_engine
python -m src.route_optimisation.vrp_solver
python -m src.anomaly_detection.anomaly_detector
```

---

## 7. Data Preprocessing & EDA Summary
- M5 wide sales (`30,490` series × `1,941` days = `59,181,090` long rows) are processed store-by-store to keep RAM bounded, joined against `calendar.csv` (`d`) and `sell_prices.csv` (`store_id`, `item_id`, `wm_yr_wk`) with strict 1-to-many row-count assertions.
- Missing pre-launch prices (`20.78%` of cells) are flagged (`price_missing=1`) rather than backfilled from future weeks.
- All 9 EDA charts and beginner-friendly interpretations are documented in [docs/eda_insights.md](docs/eda_insights.md).

---

## 8. Model Training, Evaluation & Forecast Generation
- All forecasting models use strictly chronological splits (`d_1550..d_1913` train, `d_1914..d_1941` validation) and causal shifted features (`sales.shift(1)`).
- Full comparison tables across 7-, 14-, and 28-day horizons (MAE, RMSE, WMAPE, RMSSE) are saved in [docs/evaluation_report.md](docs/evaluation_report.md) and `docs/demand_model_comparison.csv`.
- **Selected Demand Model:** `XGBoost` (28-day WMAPE `0.5288`, RMSSE `0.7737`), saved with empirical validation residual quantiles (`q10`, `q90`) for 80% prediction intervals.
- **Selected Shipment Delay Models:** `XGBoost` classifier (`ROC-AUC 0.7794`) and `RandomForestRegressor` (`MAE 0.9598` days).

---

## 9. Inference Usage & Integration Contracts
See [docs/integration_contracts.md](docs/integration_contracts.md) for exact Python calls and Pydantic JSON schemas for:
- `inference/demand_inference.py` (`predict_demand(product_id, store_id, horizon_days)`)
- `inference/shipment_inference.py` (`predict_shipment_delay(payload)`)
- `inference/supplier_inference.py` (`SupplierReliabilityService`)

---

## 10. Testing & Quality Verification
```bash
python -m pytest tests -v
```
Covers missing files, duplicate keys, empty inputs, invalid dates, unknown store/item IDs, unseen categories, missing model errors, output schema validation, seed reproducibility, and zero future target leakage.

---

## 11. Known Limitations
1. **Intermittent M5 Demand:** `68.0%` of M5 daily cells are zero; recursive point forecasts can under-predict sudden single-day promotional spikes.
2. **Pre-Delivery Shipment Signal:** Removing post-delivery leakage (`shipping date (DateOrders)`) yields realistic ~`0.78` ROC-AUC on DataCo; external carrier/weather telemetry is not present in the CSV.
3. **Supplier Failure Labels:** Olist lacks confirmed supplier bankruptcy/defect labels; scoring uses transparent operational KPIs and review proxies.
4. **Synthetic Inventory & Routing:** Inventory stock-on-hand and VRP travel matrices are synthetic until wired to Member 1's live warehouse/ERP database and real road-routing APIs.
