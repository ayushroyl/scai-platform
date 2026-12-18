# SCAI Platform — Next Phase Implementation Plan (Repository Audit & Architecture Blueprint)

> **Status:** Phase 0 Audit Complete — Awaiting User Approval before Phase 1 Implementation.  
> **Repository:** `scai-platform` (Local branch: `feature/full-stack-integration`)  
> **Scope:** Extending the existing React + Vite, FastAPI, PostgreSQL/SQLAlchemy, 6-module ML/OR, and 6-agent Agentic AI platform with custom operational datasets, customer order fulfilment & atomic inventory allocation, partner distributor backup sourcing, calamity/disruption management, shipment quantity reconciliation, customer/operator notifications, and resource-aware scheduled model retraining.

---

## 1. Repository Audit Summary: Existing Features Already Implemented

### 1.1 Backend (`backend/`)
- **FastAPI Entry Point (`backend/app/main.py`):** FastAPI v0.2.0 with CORS middleware, `/api/health`, and mounted routers: `auth.router`, `shipments.router`, `agentic.router`, `operations.router`, `websocket.router`.
- **Authentication & RBAC (`backend/app/core/security.py`, `backend/app/api/auth.py`):** Argon2 password hashing (`argon2-cffi`), PyJWT HS256 bearer tokens, `current_user`, `writer` (`admin` | `operator`), and `websocket_identity` dependencies. `User.role` enforces `admin`, `operator`, or `viewer`.
- **Database & Migrations (`backend/app/db/database.py`, `backend/alembic/`):** SQLAlchemy 2.x + Alembic with 2 migrations (`2a13af6792e8_cp1_initial_shipment_schema.py`, `4b7e2f8c1d90_cp2_inventory_and_agentic_persistence.py`) and 12 existing tables:
  - Core operations: `users`, `products`, `warehouses`, `inventory`, `inventory_transactions`, `shipments`, `shipment_events`
  - Agentic persistence: `supply_chain_events`, `agent_workflows`, `agent_executions`, `recovery_recommendations`, `approval_decisions`
- **Tracking & Agentic Persistence Services (`backend/app/services/tracking.py`, `agentic_persistence.py`):** State-machine shipment transitions (`CREATED` -> `DISPATCHED` -> `IN_TRANSIT` -> `OUT_FOR_DELIVERY` -> `DELIVERED` / `DELAYED` / `MISSING` / `CANCELLED`) with `with_for_update()` row locking; idempotent event ingestion and human approval persistence.
- **WebSockets (`backend/app/services/websocket.py`, `backend/app/api/websocket.py`):** Live `/ws/shipments` and `/ws/events` rooms authenticated via `websocket_identity`.

### 1.2 Data Science & ML/OR (`data-science/`)
- **Original Datasets (`../datasets/`):**
  - **M5 Forecasting:** `calendar.csv`, `sell_prices.csv`, `sales_train_validation.csv`, `sales_train_evaluation.csv`, `sample_submission.csv`
  - **DataCo Supply Chain:** `DataCoSupplyChainDataset.csv` (`180,519` rows x `53` cols)
  - **Olist Brazilian E-Commerce:** 9 CSV tables (`orders`, `order_items`, `sellers`, `customers`, `reviews`, `products`, `payments`, `geolocation`, `product_category_name_translation`)
- **Synthetic Datasets (`data-science/datasets/synthetic/`):** `synthetic_inventory_levels.csv`, `synthetic_routing_scenario.json`, `synthetic_routing_nodes.csv`, `inventory_recommendations.csv`.
- **Six Implemented ML/OR Modules & Inference Interfaces:**
  1. **Demand Forecasting (`inference/demand_inference.py`):** XGBoost trained on M5 (`WMAPE: 0.5293`, `RMSSE: 0.7741`, 7/14/28-day horizons).
  2. **Shipment Delay Prediction (`inference/shipment_inference.py`):** Random Forest classifier (`ROC-AUC: 0.7794`, `F1: 0.7098`) + delay-duration regressor (`MAE: 0.9598` days).
  3. **Supplier Reliability (`inference/supplier_inference.py`):** Transparent Olist seller scoring (`3,095` sellers, `LOW`/`MEDIUM`/`HIGH` risk).
  4. **Inventory Optimisation (`src/inventory_optimisation/inventory_engine.py`):** EOQ, Safety Stock, Reorder Point, ABC/XYZ analysis, stockout risk.
  5. **Route Optimisation (`src/route_optimisation/vrp_solver.py`):** Google OR-Tools VRPTW (`44.33%` distance reduction across 15 synthetic hubs).
  6. **Anomaly Detection (`src/anomaly_detection/anomaly_detector.py`):** Consensus of Isolation Forest, Local Outlier Factor, and Modified Z-Score.

### 1.3 Agentic AI (`agentic_ai/`)
- **Orchestrator & Services (`agentic_ai/orchestrator/`, `agentic_ai/services/`):** `AgentOrchestrator`, `EventIngestionService` (idempotency), `ImpactAnalysis`, `RecoveryScoring`, `HumanApprovalService` (enforces `Pending` -> `Approved` / `Rejected` human-in-the-loop gate).
- **Six Specialised Agents (`agentic_ai/agents/`):** `ShipmentAgent`, `InventoryAgent`, `SupplierAgent`, `DistributionAgent`, `ImpactAnalysisAgent`, `RecoveryPlanningAgent` inheriting `BaseAgent` with `ThreadPoolExecutor` timeout isolation.
- **Six ML/OR Adapters (`agentic_ai/adapters/`):** `DemandAdapter`, `ShipmentAdapter`, `SupplierAdapter`, `InventoryAdapter`, `RoutingAdapter`, `AnomalyAdapter` with input validation, error handling, and `synthetic_data_used` provenance flags.

### 1.4 Frontend (`frontend/`)
- **Stack:** React 18 + Vite + Tailwind CSS + React Router + Leaflet (`ShipmentMap.jsx`) + Recharts + WebSocket client (`websocketService.js`).
- **Existing Pages (`frontend/src/pages/`):** `Login.jsx`, `ExecutiveDashboard.jsx`, `ShipmentManagement.jsx`, `InventoryManagement.jsx`, `SupplierManagement.jsx`, `DisruptionManagement.jsx`, `PredictiveAnalytics.jsx`, `AgentMonitoring.jsx`, `Recommendations.jsx`, `Settings.jsx`.

### 1.5 Verified Baseline Tests
- `backend/tests`: `2 passed` (`test_cp1.py`, `test_fullstack_integration.py`)
- `agentic_ai/tests`: `17 passed`
- `data-science/tests`: `17 passed`

---

## 2. Features That Need Modification

| Component | Current Behaviour | Required Modification |
|---|---|---|
| **`inventory` table & `operations.py`** | Tracks only `available_stock`, `safety_stock`, `lead_time_days`. | Extend with `on_hand_qty`, `reserved_qty`, `damaged_qty`, `incoming_qty`, `reorder_point`, `eoq`; compute `available_stock = on_hand_qty - reserved_qty - damaged_qty` consistently (never counting unverified `incoming_qty` as available). |
| **`users` RBAC (`User.role`)** | Supports `admin`, `operator`, `viewer`. | Add `distributor` and `customer` roles (`('admin','operator','distributor','customer','viewer')`) with strict ownership isolation so distributors only access their own records and customers only access their own orders/notifications. |
| **Six Specialised Agents (`agentic_ai/agents/`)** | Handle baseline disruption events, EOQ/ROP, Olist sellers, and synthetic routing. | Extend `ShipmentAgent` (calamity/damage/missing goods/reconciliation), `InventoryAgent` (order-level allocation, reservations, replenishment avoiding double-counting incoming POs), `SupplierAgent` (distributor reliability/lead-time/capacity), `DistributionAgent` (backup distributor discovery, partial multi-distributor sourcing, backup stock reservation), `ImpactAnalysisAgent` (affected customer orders & financial impact), and `RecoveryPlanningAgent` (cost comparison across backup sourcing, rerouting, and warehouse transfers). |
| **ML Training Pipelines (`data-science/src/`)** | Train solely on M5, DataCo, and Olist historical CSVs; no automated scheduler or candidate promotion gate. | Add `datasets/custom/` ingestion with strict schema validation, leak-free feature engineering (distinguishing zero sales due to stockout from zero demand), and versioned candidate-vs-production evaluation before promotion. |
| **Existing Frontend Pages** | `InventoryManagement.jsx`, `ShipmentManagement.jsx`, `DisruptionManagement.jsx`, `PredictiveAnalytics.jsx`, `AgentMonitoring.jsx`, `Recommendations.jsx`. | Update `InventoryManagement` to display on-hand/reserved/damaged/incoming/available breakdown; update `ShipmentManagement` & `DisruptionManagement` for calamity types, cancellation risk priority, and reconciliation links. |

---

## 3. Features That Need To Be Created

1. **Custom Operational Datasets (`data-science/datasets/custom/`):**
   - 7 validated CSVs without touching original M5/DataCo/Olist files: `custom_demand_features.csv`, `custom_shipment_features.csv`, `custom_distributor_features.csv`, `custom_order_fulfillment.csv`, `custom_disruption_events.csv`, `custom_shipment_reconciliation.csv`, `dataset_metadata.csv`.
   - Schema validator, duplicate/range/date checks, provenance tracking (`historical` | `operational` | `synthetic` | `external`), PII exclusion, and `docs/custom_datasets.md`.
2. **Customer Order Management & Atomic Stock Allocation:**
   - Order placement, item allocation (`Available = On-hand - Reserved - Damaged`), shortage calculation (`max(0, Order - Available)`), concurrency-safe atomic reservations (preventing double-booking), incoming purchase order eligibility checks, ETA calculation, and lifecycle states (`PENDING`, `CONFIRMED`, `PARTIALLY_ALLOCATED`, `FULLY_ALLOCATED`, `BACKORDERED`, `CANCELLED`, `DISPATCHED`, `DELIVERED`).
3. **Intelligent Replenishment Service:**
   - Evaluates shortage + demand forecast + safety stock + reorder point + MOQ/MaxOQ + incoming POs (without double-counting) + distributor comparison, producing explainable replenishment recommendations (no auto-purchasing without approval).
4. **Partner Distributor Registry & Backup Sourcing Network:**
   - PostgreSQL-backed registry of active partner distributors, supported products, available/reserved stock, daily & emergency supply capacity, unit price, lead time, reliability score, stock verification timestamp, and optional validated CSV import.
   - Backup sourcing workflow supporting partial sourcing across multiple distributors, stock freshness validation, distributor acceptance/rejection of fulfilment requests, human approval gate, and atomic backup stock reservation.
5. **Calamity & Disruption Management Extensions:**
   - Support `Flood`, `Landslide`, `Road closure`, `Accident`, `Fire`, `Severe weather`, `Cargo damage`, `Cargo loss`, `Other operational disruption`.
   - Separate reported vs. suspected vs. confirmed quantities; keep `cancellation_threat`, `cancellation_risk`, `cancellation_request`, and `confirmed_cancellation` as distinct states (never auto-cancelling an order just because delivery is delayed).
6. **Shipment Quantity Reconciliation System:**
   - Dispatch manifest (`loaded_qty`) vs. destination receipts (`good_received_qty`, `damaged_received_qty`, `missing_qty = loaded_qty - good_received_qty - damaged_received_qty`).
   - Support multiple partial receipts tracking `remaining_qty` without prematurely classifying outstanding in-transit quantities as missing before receipt and investigation conditions justify it.
7. **Customer & Operator Notifications:**
   - Persistent `notifications` table + WebSocket delivery (`/ws/events` & `/ws/notifications`) for order confirmations, stock availability, partial fulfilment, delays, calamities, updated ETAs, reconciliation discrepancies, and retraining/drift alerts.
8. **Resource-Aware Scheduled Model Retraining & Model Registry:**
   - Configurable scheduler (default window `00:00–04:00` local time, resource checks every `5–10` min, min idle `10` min, `CPU < 40%`, `RAM < 70%`, max `1` concurrent training job).
   - Data eligibility, quality, and drift checks (PSI / feature distribution shift / error degradation).
   - Versioned model registry (`TrainingJob`, `ModelRegistry`, `ModelEvaluation`, `DatasetVersion`), candidate vs. production metric gating, human approval before production promotion, and instant rollback.
9. **New Frontend Views:**
   - Customer Orders & Allocation Page, Partner Distributor Registry & Backup Sourcing Page, Shipment Reconciliation Page, Notifications Center, and Model Training & Monitoring Dashboard.

---

## 4. Database Architecture: Reuse vs. New Tables

### 4.1 Existing Tables Reused / Extended (12 Tables)
- **Reused As-Is:** `warehouses` (optionally add nullable `latitude`/`longitude`), `inventory_transactions`, `shipment_events`, `supply_chain_events`, `agent_workflows`, `agent_executions`, `recovery_recommendations`, `approval_decisions`.
- **Extended:**
  - `users`: broaden `ck_users_role` to `('admin','operator','distributor','customer','viewer')`.
  - `products`: add optional `unit_cost`, `holding_rate`, `ordering_cost`, `abc_class`, `xyz_class`.
  - `inventory`: add `on_hand_qty`, `reserved_qty`, `damaged_qty`, `incoming_qty`, `reorder_point`, `eoq` (keeping `available_stock` synchronized as `on_hand_qty - reserved_qty - damaged_qty`).
  - `shipments`: add optional `order_id`, `origin_warehouse_id`, `carrier_id`, `loaded_qty`, `route_distance_km`.

### 4.2 New Tables Required (Alembic Migration 3)
1. `customers` — Customer profiles (linked optionally to `users.id`), tier/priority, contact preferences (excluded from ML features).
2. `customer_orders` & `customer_order_items` — Order header, status (`PENDING`, `CONFIRMED`, `PARTIALLY_ALLOCATED`, `FULLY_ALLOCATED`, `BACKORDERED`, `CANCELLED`, `DISPATCHED`, `DELIVERED`), `original_eta`, `updated_eta`, `cancellation_risk_flag`, line-item `ordered_qty`, `allocated_qty`, `shortage_qty`.
3. `stock_reservations` — Atomic reservation ledger linking `customer_order_items.id` and `inventory.id` (`reserved_qty`, `status`, `expires_at`, `created_at`).
4. `purchase_orders` & `purchase_order_items` — Incoming replenishment POs (`expected_arrival`, `status`, `ordered_qty`, `received_qty`) so replenishment avoids double-counting.
5. `partner_distributors` & `distributor_product_stocks` — Central Partner Distributor Registry (distinct from historical Olist `seller_id`), coordinates, `partnership_status`, `available_qty`, `reserved_qty`, `daily_capacity`, `emergency_capacity`, `unit_price`, `lead_time_days`, `reliability_score`, `last_stock_verified_at`.
6. `backup_stock_reservations` — Atomic backup reservations linked to `recovery_recommendations.id` / `customer_orders.id` and `distributor_product_stocks.id`.
7. `disruption_incidents` — Structured calamity/disruption records (`disruption_type`, `severity_level`, `reported_qty`, `suspected_qty`, `confirmed_damage_qty`, `confirmed_missing_qty`, `recovery_status`, `is_synthetic`) linked to `shipments.id` and `supply_chain_events.id`.
8. `shipment_manifests`, `shipment_receipts`, `shipment_discrepancies` — Dispatch `loaded_qty`, destination `good_received_qty`, `damaged_received_qty`, `missing_qty`, partial receipt support, `evidence_reference`, `investigation_status`.
9. `notifications` — Persistent customer and operator notifications (`recipient_role`, `recipient_user_id`, `category`, `title`, `message`, `is_read`, `reference_type`, `reference_id`, `created_at`).
10. `dataset_versions`, `training_jobs`, `model_registry`, `model_evaluations` — Reproducible dataset snapshots, resource-aware training job logs (`status`: `SCHEDULED`/`RUNNING`/`POSTPONED`/`COMPLETED`/`FAILED`), model artifact versions (`PRODUCTION`/`CANDIDATE`/`ARCHIVED`), evaluation metrics, and promotion/rollback audit trail.

---

## 5. New & Extended API Endpoints

All new endpoints follow `/api/*` conventions with JWT authentication (`current_user` for reads, `writer` for mutations, and customer ownership checks for customer views):

- **Orders & Allocation (`/api/orders`):**
  - `POST /api/orders` — Create order & run atomic stock allocation
  - `GET /api/orders`, `GET /api/orders/{order_id}` — List/detail orders with allocation & ETA
  - `POST /api/orders/{order_id}/cancel` — Record customer cancellation / `POST /api/orders/{order_id}/flag-risk` — Mark cancellation threat
- **Replenishment (`/api/inventory/replenishment`):**
  - `POST /api/inventory/replenishment/evaluate` — Trigger `InventoryAgent` replenishment analysis (considers incoming POs & distributor options)
- **Partner Distributors (`/api/distributors`):**
  - `GET /api/distributors`, `POST /api/distributors`, `PATCH /api/distributors/{id}` — Registry CRUD
  - `PUT /api/distributors/{id}/stock` — Update & verify distributor stock (`last_stock_verified_at`)
  - `POST /api/distributors/import-csv` — Validated CSV import (non-authoritative helper into PostgreSQL)
  - `POST /api/distributors/backup-sourcing/evaluate` — Multi-distributor partial sourcing comparison
- **Calamities & Reconciliation (`/api/shipments`, `/api/disruptions`):**
  - `POST /api/disruptions/report` — Report calamity/disruption & trigger orchestrator workflow
  - `POST /api/shipments/{tracking_id}/manifest` — Record dispatch `loaded_qty`
  - `POST /api/shipments/{tracking_id}/reconcile` — Record receiving quantities & auto-detect discrepancies
  - `GET /api/shipments/{tracking_id}/reconciliations`, `PATCH /api/discrepancies/{id}` — Audit & investigation resolution
- **Notifications (`/api/notifications`):**
  - `GET /api/notifications`, `PATCH /api/notifications/{id}/read`
- **Model Retraining & Registry (`/api/mlops`):**
  - `GET /api/mlops/models` — List registered models, versions, metrics, production/candidate status
  - `GET /api/mlops/training-jobs` — List scheduled, postponed, running, and completed jobs with CPU/RAM snapshots
  - `POST /api/mlops/training-jobs/trigger` — Request resource-checked training evaluation
  - `POST /api/mlops/models/{version_id}/promote` & `POST /api/mlops/models/{version_id}/rollback` — Human-approved promotion & rollback
  - `GET /api/mlops/config`, `PUT /api/mlops/config` — Configure training window (`00:00–04:00`), CPU/RAM thresholds, idle minutes

---

## 6. ML Pipeline Modifications

1. **Custom Dataset Integration (`data-science/src/preprocessing/custom_loader.py`):**
   - Strictly validates `datasets/custom/*.csv` schemas, non-negative quantities, reconciliation equation (`missing_qty = loaded_qty - good_received_qty - damaged_received_qty`), timestamps, and `is_synthetic` provenance tags.
   - Excludes all PII (`username`, `password_hash`, emails, customer names) from feature matrices.
2. **Stockout-Aware Demand Features:**
   - Uses `stockout_flag` and `stockout_duration_hours` from `custom_demand_features.csv` so observed zero sales during a stockout are masked/weighted separately from true zero demand.
3. **Leak-Free Shipment Delay Features:**
   - Excludes post-delivery columns (`cargo_damage_flag` confirmed post-receipt, `actual_delivery_date`) from pre-dispatch delay prediction features.
4. **Automated Retraining & Promotion Gate (`data-science/src/retraining/`):**
   - Supports per-capability policies:
     - *Demand Forecasting (XGBoost)* & *Shipment Delay (RandomForest)* & *Anomaly Detection (IsolationForest/LOF)*: Full candidate retraining when new validated rows >= minimum threshold or drift detected, followed by holdout metric comparison against current production model.
     - *Supplier/Distributor Reliability*: Deterministic score recalculation from verified delivery/fulfilment records.
     - *Inventory & OR-Tools VRP*: Parameter/cost refresh without unnecessary ML retraining.

---

## 7. Frontend Modifications (`frontend/src/`)

### Frontend Development Rule
- **Do not postpone all UI development until Phase 10.** Build and connect each feature's corresponding role-based UI views alongside its backend implementation in Phases 3–9, using Phase 10 for final cross-module integration, responsive polish, and optional intelligence enhancements (what-if simulation, multi-warehouse transfers, FEFO expiry awareness, bottleneck identification).

### Role-Based Interface Views (Single Unified React App)
1. **Admin / Executive Control Tower:** Overall supply-chain health, total orders, active/delayed shipments, inventory availability, stockout alerts, supplier & distributor performance, disruption alerts, recovery performance, demand forecasts, agent monitoring, and model training/evaluation status.
2. **Operator Interface:** Extend `InventoryManagement.jsx`, `ShipmentManagement.jsx`, `DisruptionManagement.jsx`, plus order management, allocation, reconciliation, partner distributor management, backup sourcing, recovery approval/rejection, and notifications.
3. **Partner Distributor Interface (`DistributorPortal.jsx`):** Own-record-scoped distributor dashboard, product inventory management, available/reserved stock, emergency capacity, incoming backup sourcing requests (accept/reject), fulfilment status, and inventory update history.
4. **Customer Interface (`CustomerPortal.jsx`):** Customer registration/login, product browsing, order placement, My Orders, allocation status, shipment tracking, original & revised ETA, delay/partial-fulfilment notifications, and cancellation requests.

---

## 8. Dependencies & 12-Phase Implementation Order

### 8.1 New Dependencies
- **`psutil`** (`backend/requirements.txt` & `data-science/requirements.txt`): Cross-platform CPU and RAM monitoring for the resource-aware training scheduler (with clean fallback if unavailable).
- No new external brokers, cloud services, or IoT frameworks will be added.

### 8.2 Phased Implementation Order
- **Phase 0 (Complete):** Repository audit & `docs/next_phase_implementation_plan.md`.
- **Phase 1 (Complete & Verified):** `datasets/custom/` (7 CSVs), `compute_replenishment_qty()`, extended validation, 17 tests in `test_custom_datasets.py`, and `docs/custom_datasets.md`.
- **Phase 2 (Complete & Verified):** Extended `User`, `Product`, `Warehouse`, `Inventory`, and `Shipment`; added 12 Phase 2 tables, atomic reservation/reconciliation helpers, Alembic migration `9c4e1a2b3d50`, and `docs/database_architecture.md`.
- **Phase 3 (Complete & Verified):** Customer Order Management & Multi-Warehouse Allocation (`backend/app/services/orders.py`, `backend/app/api/orders.py`, `CustomerOrders.jsx`, `docs/phase3_orders_and_allocation.md`).
- **Phase 4 (Complete & Verified):** Partner Distributor Registry, Discovery & Backup Sourcing (`backend/app/services/distributors.py`, `backend/app/api/distributors.py`, migration `a1b2c3d4e5f6`, `PartnerDistributors.jsx`).
- **Phase 5 (Complete & Verified):** Intelligent Inventory Replenishment (`backend/app/services/replenishment.py`, `replenishment_scheduler.py`, migration `b2c3d4e5f6a7`, `ReplenishmentDashboard.jsx`).
- **Phase 6 (Complete & Verified):** Calamity & Disruption Management with Recovery Orchestration (`backend/app/services/disruptions.py`, `backend/app/api/disruptions.py`, migration `c3d4e5f6a7b8`, `CalamityRecoveryPanel.jsx`, `docs/phase6_calamity_and_disruption_management.md`).
- **Phase 7 (Complete & Verified):** Intelligent Shipment Reconciliation & Goods Receipt Management (`backend/app/services/reconciliation.py`, `backend/app/api/reconciliation.py`, migration `d4e5f6a7b8c9`, `ShipmentReconciliation.jsx`, `docs/phase7_intelligent_shipment_reconciliation.md`).
- **Phase 8 (Complete & Verified):** Intelligent Customer, Operator & Distributor Notification System (`backend/app/services/notifications.py`, `backend/app/api/notifications.py`, user-scoped `websocket.py`, migration `e5f6a7b8c9d0`, `Navbar.jsx`, `Notifications.jsx`, `docs/phase8_notification_system.md`).
- **Phase 9 (Complete & Verified):** Automatic Model Retraining, Model Registry & Intelligent Lifecycle Management (`backend/app/services/ml_lifecycle.py`, `training_scheduler.py`, `backend/app/api/ml_lifecycle.py`, migration `f6a7b8c9d0e1`, `MLLifecyclePanel.jsx`, `docs/phase9_model_lifecycle_management.md`).
- **Phase 10 (Complete & Verified):** Complete Frontend Integration & Enterprise UI/UX (`CustomerPortal.jsx`, `DistributorPortal.jsx`, `PermissionGuard.jsx`, shared singleton `websocketService.js`, role-filtered `Sidebar.jsx`, lazy-loaded `App.jsx`, `docs/phase10_frontend_integration.md`).
- **Phase 11 (Complete & Verified on SQLite):** Full Integration, Security & Verification (`conftest.py` WinError 32 fix, login rate limiting in `auth.py`, `test_phase11_verification.py` real promoted/rollback inference & security checks, `docs/phase11_integration_security_testing.md`). Live PostgreSQL & headless browser viewport verification remain outstanding.
- **Phase 12 (Complete — Documentation & Academic Handover):** Consolidated `README.md`, `project_architecture.md`, `database_architecture.md`, `data_science_and_ml.md`, `agentic_ai_architecture.md`, `api_reference.md`, `user_manual.md`, `datasets_and_data_provenance.md`, `model_lifecycle_and_retraining.md`, `security_and_access_control.md`, `testing_and_verification.md`, `final_project_report.md`, and `phase12_final_documentation.md`.

---

## 9. Testing Strategy & Compatibility Notes

### 9.1 Testing Strategy
- Keep all **36 existing tests** passing (`backend`: 2, `agentic_ai`: 17, `data-science`: 17).
- Add targeted pytest suites for:
  - Custom dataset schema validation, reconciliation formula, duplicate detection, and provenance separation.
  - Concurrent order stock reservation race conditions (ensuring two simultaneous orders cannot double-reserve the same stock).
  - Replenishment double-counting prevention with incoming POs.
  - Backup distributor stock freshness, partial multi-distributor sourcing, and approval gating.
  - Calamity workflow (reported vs. suspected vs. confirmed separation, cancellation-risk prioritization) & shipment reconciliation (`missing_qty = loaded - good - damaged`).
  - Retraining scheduler window/CPU/RAM gating, job postponement, candidate vs. production comparison, human approval before promotion, and rollback.
  - Frontend `npm run build` verification and API contract tests.

### 9.2 Potential Compatibility Issues Identified
1. **SQLite vs. PostgreSQL Concurrency:** Local dev/test uses SQLite (`scai_local.db`) where `SELECT ... FOR UPDATE` is a no-op, whereas PostgreSQL enforces row locks. Stock reservation and backup stock reservation **must** use atomic conditional `UPDATE` statements (e.g., `UPDATE inventory SET reserved_qty = reserved_qty + :qty WHERE id = :id AND (on_hand_qty - reserved_qty - damaged_qty) >= :qty`) inside DB transactions so concurrency safety holds on **both** SQLite and PostgreSQL.
2. **ML Library Version Consistency:** Models are trained and loaded in `data-science/.venv` (`scikit-learn 1.10.0`, `xgboost 3.4.1`, `Python 3.13.7`). Retraining jobs must execute using the same environment/version metadata stored in `ModelRegistry` to avoid `InconsistentVersionWarning` / pickle errors.
3. **Zero Blocking on API Threads:** The retraining scheduler must run in an isolated background thread/subprocess with low priority and never block FastAPI request handling; CPU/RAM checks must abort/postpone scheduling before starting heavy `XGBoost`/`RandomForest` training.
4. **Git Discipline:** No Git commands (`commit`, `push`, `merge`) will be executed until explicit user approval is given.
