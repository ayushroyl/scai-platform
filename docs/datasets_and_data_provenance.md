# SCAI Platform — Datasets and Data Provenance

## 1. Dataset Inventory & Provenance

| Dataset | Purpose | Data Type | Important Limitations |
|---|---|---|---|
| **M5 Forecasting** (`sales_train_validation.csv`, `calendar.csv`, `sell_prices.csv`) | Demand forecasting training & evaluation | Historical retail benchmark | Reflects Walmart historical daily unit sales; does not contain live warehouse stockouts |
| **DataCo Supply Chain** (`DataCoSupplyChainDataset.csv`) | Shipment delay classification & duration regression | Historical logistics benchmark | Static historical snapshot; excludes live GPS/traffic feeds; post-delivery columns excluded from inference/training |
| **Olist Brazilian E-Commerce** (`olist_orders_dataset.csv`, `olist_order_items_dataset.csv`, `olist_sellers_dataset.csv`) | Cross-dataset delay benchmark & supplier reliability scoring | Historical marketplace benchmark | Olist sellers are historical marketplace sellers, **not** operational SCAI partner distributors |
| **Custom Operational Datasets** (`data-science/datasets/custom/*.csv`) | Phase 1 extended demand, shipment, distributor, order, disruption, reconciliation schemas & metadata | Controlled synthetic / operational template (`is_synthetic` labelled) | Generated deterministically for schema/validation/development; never represented as real production records |

## 2. Custom Operational CSVs (`data-science/datasets/custom/`)
1. `custom_demand_features.csv` — Stockout flags, promo/discount, supplier lead times, reorder/safety stock.
2. `custom_shipment_features.csv` — Origin/destination coordinates, route distance, carrier on-time rate, weather/road flags.
3. `custom_distributor_features.csv` — Partner distributor MOQ/MaxOQ, available/reserved stock, lead times.
4. `custom_order_fulfillment.csv` — Allocated vs shortage vs eligible incoming vs replenishment quantities (`net_shortage = max(0, shortage_qty - eligible_incoming_qty)`).
5. `custom_disruption_events.csv` — `REPORTED`, `SUSPECTED`, and `CONFIRMED` disruption records.
6. `custom_shipment_reconciliation.csv` — `loaded_qty = good_received + damaged_received + remaining + missing`.
7. `dataset_metadata.csv` — Source provenance (`historical`, `synthetic`, `operational`) and schema metadata.

## 3. Data Quality, Leakage & Privacy Rules
- **No Post-Delivery Leakage:** Shipment delay training strictly rejects `Days for shipping (real)`, `actual_delivery_date`, and `Delivery Status` (`validate_training_dataset` in `backend/app/services/ml_lifecycle.py`), and filters to verified completed deliveries.
- **No Unverified PII:** Customer PII columns are rejected by `validate_custom_datasets()`.
- **Provenance Separation:** `is_synthetic` and `source_type` flags keep historical benchmarks, synthetic scenarios, and live operational DB records strictly separated.
