# SCAI Platform — Phase 5: Intelligent Inventory Replenishment

> **Backend Service:** `backend/app/services/replenishment.py`  
> **FastAPI Router:** `backend/app/api/replenishment.py`  
> **Alembic Migration:** `b2c3d4e5f6a7_phase5_replenishment_models.py`  
> **Frontend UI:** `frontend/src/pages/ReplenishmentDashboard.jsx`, `frontend/src/services/replenishmentService.js`

---

## 1. Inventory & Replenishment Formulas
- **Available Stock:** `max(0, on_hand_qty - reserved_qty - damaged_qty)` (excludes reserved, damaged, and unreceived incoming POs).
- **Eligible Incoming Stock:** Sum of `(ordered_qty - received_qty)` strictly for `PurchaseOrder` rows in `APPROVED`, `ORDERED`, or `PARTIALLY_RECEIVED` status.
- **Safety Stock:**
  - Statistical when demand & lead-time variability exist: `ceil(z * sqrt(lead_time * demand_std^2 + avg_daily_demand^2 * lead_time_std^2))` (`statistical_demand_leadtime`).
  - Explicit fallback policy otherwise (`fallback_policy`).
- **Reorder Point (ROP):** `ceil(avg_daily_demand * lead_time) + safety_stock`.
- **Target Stock & Basic Shortage:** `target = ceil(avg_daily_demand * (lead_time + review_period)) + safety_stock`; `shortage = max(0, target - available_qty - eligible_incoming_qty)`.
- **EOQ:** `round(sqrt((2 * annual_demand * ordering_cost) / (unit_cost * holding_rate)))` when `unit_cost`, `holding_rate`, and `ordering_cost` are positive; marked unavailable (`None`) otherwise.

---

## 2. Forecast, Approval & Receipt Integrity
- Reuses M5 XGBoost (`DemandAdapter`) when SKU maps cleanly (`M5 XGBoost (benchmark)`), falling back explicitly to operational order/safety history (`operational_order_history_fallback` / `operational_safety_policy_fallback`) without pretending fallbacks are ML forecasts.
- `approve_replenishment_recommendation()` uses conditional SQL `UPDATE ... WHERE status IN ('GENERATED', 'PENDING_REVIEW')` to prevent duplicate PO creation on concurrent approvals.
- `receive_purchase_order_atomic()` uses `PurchaseOrderReceipt.idempotency_key` + conditional `UPDATE PurchaseOrder ... WHERE received_qty + :qty <= ordered_qty` and only credits `Inventory.on_hand_qty` / `available_stock` upon verified receipt.

---

## 3. Automatic Replenishment Monitoring Scheduler
- **Implementation:** `ReplenishmentMonitorScheduler` in `backend/app/services/replenishment_scheduler.py`, started and stopped cleanly via FastAPI's `lifespan` hook in `backend/app/main.py`.
- **Configuration:** Interval controlled by `SCAI_REPLENISHMENT_INTERVAL_SECONDS` (default `300` seconds) and enable/disable toggle persisted in `replenishment_configs.auto_monitor_enabled` (`GET/PUT /api/replenishment/config`).
- **Overlap & Safety Guarantees:** `_MONITOR_LOCK` (`threading.Lock`) prevents overlapping executions between scheduled ticks and manual `POST /api/replenishment/monitor` calls; active `(product_id, warehouse_id)` recommendations are never duplicated, and automatic monitoring **never** auto-approves recommendations, creates purchase orders, or modifies physical stock. Live scheduler status is exposed at `GET /api/replenishment/monitor/status`.

---

## 4. Known Limitations & PostgreSQL Status
- Local verification ran against SQLite (`PRAGMA foreign_keys=ON`); live PostgreSQL row-locking concurrency remains unverified until executed against a live PostgreSQL server.
