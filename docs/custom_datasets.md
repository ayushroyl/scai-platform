# SCAI Custom Operational Datasets Documentation

> **Location:** `data-science/datasets/custom/`  
> **Generator & Validator:** `data-science/src/preprocessing/custom_datasets.py`  
> **Provenance:** Controlled synthetic operational extensions (`is_synthetic=True`, `source_type="synthetic"`). Original M5, DataCo, Olist, and existing `data-science/datasets/synthetic/` datasets remain completely untouched.

---

## 1. Purpose & Design Rules

The custom operational datasets bridge the gap between historical public benchmarks (M5 retail sales, DataCo shipping records, Olist marketplace sellers) and real-world supply chain workflows:
- Distinguishing **zero sales caused by stockouts** from true zero demand.
- Modeling **pre-dispatch vs. post-delivery** shipment attributes without target leakage.
- Separating **active Partner Distributors** (`DIST-*`) from historical Olist marketplace sellers (`seller_id` left blank).
- Enforcing **available stock** (`on_hand_qty - reserved_qty - damaged_qty`) and **shortage** (`max(0, order_qty - allocated_qty)`) invariants.
- Distinguishing **reported / suspected** calamities from **confirmed** cargo damage or loss.
- Supporting **multi-part partial shipment receipts** without prematurely classifying in-transit remaining quantities as missing.
- Excluding all Personal Identifiable Information (PII such as emails, names, addresses, or passwords).

---

## 2. Generated Dataset Summary

| File | Rows | Columns | Primary / Composite Key | Purpose |
|---|---:|---:|---|---|
| `custom_demand_features.csv` | 200 | 22 | `(item_id, store_id, date)` | Stockout-aware daily demand, promo, lead time & inventory levels |
| `custom_shipment_features.csv` | 30 | 21 | `shipment_id` | Route coordinates, weather/flood/landslide risk, dispatch delays |
| `custom_distributor_features.csv` | 20 | 21 | `(distributor_id, product_id)` | Partner distributor stock, capacity, SLA & emergency supply |
| `custom_order_fulfillment.csv` | 40 | 19 | `order_id` | Order allocation, shortage, replenishment, ETA & cancellation risk |
| `custom_disruption_events.csv` | 9 | 19 | `disruption_event_id` | Calamities, severity, reported vs. confirmed impact & recovery |
| `custom_shipment_reconciliation.csv` | 12 | 14 | `reconciliation_id` | Dispatch manifest vs. partial/final receipts & investigation status |
| `dataset_metadata.csv` | 6 | 11 | `record_id` | Source provenance, schema version, row counts & quality score |

---

## 3. Column & Business Rule Specifications

### 3.1 `custom_demand_features.csv`
- **Identifiers & Keys:** `item_id` (M5-compatible SKUs like `FOODS_1_001`), `store_id` (`CA_1`, `CA_2`), `date` (`YYYY-MM-DD`), `supplier_id`.
- **Inventory & Stockout Fields:** `on_hand_qty`, `reserved_qty`, `damaged_qty`, `incoming_qty`, `reorder_point`, `safety_stock`, `stockout_flag` (`0`/`1`), `stockout_duration_hours`.
- **Commercial & Disruption Context:** `promo_flag`, `discount_pct`, `unit_cost`, `supplier_lead_time_days`, `actual_lead_time_days`, `holiday_flag`, `local_event_flag`, `weather_disruption_flag`, `product_lifecycle_stage`, `is_synthetic`.

### 3.2 `custom_shipment_features.csv`
- **Pre-dispatch / Route Features:** `shipment_id`, `order_id`, `origin_warehouse_id`, `origin_lat`, `origin_lng`, `destination_lat`, `destination_lng`, `route_distance_km`, `carrier_id`, `carrier_on_time_rate`, `weather_severity`, `road_closure_flag`, `flood_risk_level`, `landslide_risk_level`, `traffic_delay_minutes`, `dispatch_delay_hours`, `disruption_event_id`, `recovery_required_flag`.
- **Post-delivery Outcome Columns (Leakage-Restricted):** `cargo_damage_flag`, `cargo_missing_qty` — **must be excluded** from pre-dispatch delay prediction features.

### 3.3 `custom_distributor_features.csv`
- **Fields:** `distributor_id`, `seller_id` (empty string so historical Olist sellers are never misrepresented as active partners), `product_id`, `available_stock`, `reserved_stock`, `daily_capacity`, `actual_lead_time_days`, `promised_lead_time_days`, `on_time_delivery_rate`, `order_fulfilment_rate`, `cancellation_rate`, `damage_rate`, `return_rate`, `minimum_order_quantity`, `maximum_order_quantity`, `emergency_supply_capacity`, `unit_purchase_cost`, `partnership_status` (`ACTIVE`/`PROBATION`/`SUSPENDED`), `backup_supplier_flag`, `last_stock_verified_at`, `is_synthetic`.

### 3.4 `custom_order_fulfillment.csv`
- **Fields:** `order_id`, `customer_id` (anonymized `CUST-XXXX`, zero PII), `product_id`, `order_qty`, `order_timestamp`, `warehouse_id`, `on_hand_qty`, `reserved_qty`, `damaged_qty`, `incoming_qty`, `allocated_qty`, `shortage_qty`, `replenishment_qty`, `backup_distributor_id`, `original_eta`, `updated_eta`, `cancellation_risk` (`LOW`/`MEDIUM`/`HIGH`), `fulfilment_status`, `is_synthetic`.
- **Allocation & Shortage Invariants:**
  - `available_stock = max(0, on_hand_qty - reserved_qty - damaged_qty)`
  - `allocated_qty <= available_stock` (never counts `incoming_qty` as physically available)
  - `shortage_qty = max(0, order_qty - allocated_qty)`
- **Replenishment Formula & Incoming-Stock Policy (`compute_replenishment_qty`):**
  - `net_shortage = max(0, shortage_qty - max(0, eligible_incoming_qty))`
  - `replenishment_qty = net_shortage + max(0, safety_buffer)` when `net_shortage > 0`, else `0` (default configurable `DEFAULT_SAFETY_BUFFER = 40`).
  - Incoming purchase orders are netted against `shortage_qty` before adding the safety buffer so incoming stock is never double-counted. If `eligible_incoming_qty >= shortage_qty`, `replenishment_qty = 0`.

### 3.5 `custom_disruption_events.csv`
- **Supported Types:** `Flood`, `Landslide`, `Road closure`, `Accident`, `Fire`, `Severe weather`, `Cargo damage`, `Cargo loss`, `Other operational disruption`.
- **Verification Rule:** `reported_status` (`REPORTED`, `SUSPECTED`, `CONFIRMED`) prevents unconfirmed reports from recording `confirmed_damage_qty > 0` or `confirmed_missing_qty > 0`.

### 3.6 `custom_shipment_reconciliation.csv`
- **Fields:** `reconciliation_id`, `shipment_id`, `receipt_sequence`, `loaded_qty`, `good_received_qty`, `damaged_received_qty`, `remaining_qty`, `missing_qty`, `receipt_timestamp`, `received_by`, `discrepancy_reason`, `evidence_reference`, `investigation_status`, `is_synthetic`.
- **Multi-Part Receipt Example (`SHP-2026-0024`):** Loaded `1000` -> Receipt 1 (`400` good, `600` remaining, `0` missing, `PARTIAL_RECEIPT_OPEN`) -> Receipt 2 (`300` good, `300` remaining, `0` missing, `PARTIAL_RECEIPT_OPEN`) -> Receipt 3 (`200` good, `50` damaged, `0` remaining, `50` missing, `UNDER_INVESTIGATION`).

---

## 4. Validation Rules & Cross-Dataset Constraints

`validate_custom_datasets()` enforces:
- **Shipment Feature Ranges:** `route_distance_km >= 0`, `traffic_delay_minutes >= 0`, `dispatch_delay_hours >= 0`, `cargo_missing_qty >= 0`, and `[0, 1]` bounds on `carrier_on_time_rate`, `weather_severity`, `flood_risk_level`, and `landslide_risk_level`.
- **Demand & Distributor Constraints:** Non-negative quantities, `reserved_qty <= on_hand_qty`, `damaged_qty <= on_hand_qty`, `reserved_stock <= available_stock`, and `minimum_order_quantity <= maximum_order_quantity`.
- **Replenishment No-Double-Counting:** Rejects rows where `net_shortage == 0` (`incoming_qty >= shortage_qty`) yet `replenishment_qty > 0`, or where `replenishment_qty < 0`.
- **Cross-Dataset Relationships (preserving valid optional empty strings):**
  - `custom_shipment_features.order_id` -> `custom_order_fulfillment.order_id`
  - `custom_disruption_events.shipment_id` -> `custom_shipment_features.shipment_id`
  - `custom_shipment_reconciliation.shipment_id` -> `custom_shipment_features.shipment_id`
  - Non-empty `backup_distributor_id` / `recovery_distributor_id` -> `custom_distributor_features.distributor_id`
  - Non-empty `custom_shipment_features.disruption_event_id` -> `custom_disruption_events.disruption_event_id`

## 5. Reproducibility & Validation Commands

Run from `scai-platform/data-science`:

```powershell
# Regenerate and validate all 7 CSVs
.\.venv\Scripts\python.exe src\preprocessing\custom_datasets.py

# Run dataset validation tests
.\.venv\Scripts\python.exe -m pytest tests\test_custom_datasets.py -v
```

## 6. Known Limitations
1. All 7 CSVs in `datasets/custom/` are synthetic (`is_synthetic=True`) seed/training extensions; live operational data in production must reside in PostgreSQL.
2. `seller_id` in `custom_distributor_features.csv` is intentionally blank to avoid conflating Olist historical sellers with partner distributors.
