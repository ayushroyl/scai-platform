# SCAI Platform — Database Architecture

## 1. Overview & Migration History
All database tables are managed via SQLAlchemy 2.x (`Base`) and Alembic migrations under `backend/alembic/versions/`:

| Revision | Down Revision | Description |
|---|---|---|
| `2a13af6792e8` | `None` | Initial shipment & tracking schema (`users`, `shipments`, `shipment_events`) |
| `4b7e2f8c1d90` | `2a13af6792e8` | Products, warehouses, inventory, transactions & agentic persistence |
| `9c4e1a2b3d50` | `4b7e2f8c1d90` | Phase 2 core tables: orders, reservations, distributors, manifests, receipts, reconciliation, disruptions, notifications |
| `a1b2c3d4e5f6` | `9c4e1a2b3d50` | Phase 4 distributor partnership statuses & verification columns |
| `b2c3d4e5f6a7` | `a1b2c3d4e5f6` | Phase 5 replenishment recommendations, PO receipts, replenishment config |
| `c3d4e5f6a7b8` | `b2c3d4e5f6a7` | Phase 6 disruption lifecycle, recovery plan options & execution records |
| `d4e5f6a7b8c9` | `c3d4e5f6a7b8` | Phase 7 `shipment_manifest_lines` & broadened reconciliation investigation fields |
| `e5f6a7b8c9d0` | `d4e5f6a7b8c9` | Phase 8 extended `customer_notifications` & `notification_preferences` |
| `f6a7b8c9d0e1` | `e5f6a7b8c9d0` | Phase 9 `model_registry`, `model_versions`, `training_jobs`, `model_promotion_records`, `training_scheduler_config` |

## 2. Entity-Relationship Diagram
```mermaid
erDiagram
    users ||--o{ customer_orders : places
    users ||--o{ partner_distributors : owns
    users ||--o{ customer_notifications : receives
    users ||--|| notification_preferences : configures
    products ||--o{ inventory : stocked_in
    warehouses ||--o{ inventory : holds
    inventory ||--o{ inventory_transactions : logs
    customer_orders ||--o{ customer_order_items : contains
    customer_order_items ||--o{ inventory_reservations : reserves
    partner_distributors ||--o{ distributor_product_inventory : stocks
    distributor_product_inventory ||--o{ backup_sourcing_requests : fulfills
    shipments ||--|| shipment_manifests : dispatched_via
    shipment_manifests ||--o{ shipment_manifest_lines : lists
    shipment_manifests ||--o{ shipment_receipts : receives
    shipments ||--|| shipment_reconciliations : reconciled_by
    disruption_events ||--o{ recovery_plan_options : proposes
    recovery_plan_options ||--o{ recovery_execution_records : executes
    model_registry ||--o{ model_versions : tracks
```

## 3. Core Models & Integrity Constraints
- **Users (`users`)**: `id` (PK), `username` (unique, indexed), `password_hash`, `role` (`admin`, `operator`, `distributor`, `customer`, `viewer`).
- **Inventory & Reservations (`inventory`, `inventory_transactions`, `inventory_reservations`)**:
  - `inventory` tracks `on_hand_qty`, `reserved_qty`, `damaged_qty`, `incoming_qty`, `available_stock`, `safety_stock`, `reorder_point`, `lead_time_days`.
  - Check constraints enforce non-negative quantities and `available_stock = max(0, on_hand_qty - reserved_qty - damaged_qty)`.
  - `inventory_transactions` enforces `UniqueConstraint("shipment_id", "transaction_type", name="uq_shipment_transaction")` (partial receipts set `shipment_id=None` and reference the manifest/receipt in `reason`).
- **Customer Orders (`customer_orders`, `customer_order_items`)**: Unique `order_number`, optional `idempotency_key`, allocation/shortage totals per line.
- **Partner Distributors (`partner_distributors`, `distributor_product_inventory`, `backup_sourcing_requests`)**: Check constraints on `partnership_status`, `reliability_score` (`0..1`), `physical_stock >= reserved_stock + damaged_stock`, and unique `idempotency_key`.
- **Replenishment (`replenishment_recommendations`, `purchase_orders`, `purchase_order_receipts`, `replenishment_config`)**: Tracks EOQ/ROP recommendations, approved POs, and verified PO receipts.
- **Disruptions & Recovery (`disruption_events`, `recovery_plan_options`, `recovery_execution_records`)**: Enforces `REPORTED`/`SUSPECTED`/`CONFIRMED` verification separation, human approval gating (`PENDING`/`APPROVED`/`REJECTED`), and idempotent execution records.
- **Reconciliation (`shipment_manifests`, `shipment_manifest_lines`, `shipment_receipts`, `shipment_reconciliations`)**: Enforces `ck_recon_balance`:
  `total_good_received + total_damaged_received + remaining_qty + missing_qty = loaded_qty`.
- **Notifications (`customer_notifications`, `notification_preferences`)**: Composite index `ix_notif_recipient_read_created`, unique `idempotency_key`, `priority`, `delivery_status`, `external_status`.
- **ML Lifecycle (`model_registry`, `model_versions`, `training_jobs`, `model_promotion_records`, `training_scheduler_config`)**: Unique `(model_name, version)`, lifecycle status checks, SHA-256 `artifact_checksum`, and audit promotion/rollback history.
- **Agentic Persistence (`supply_chain_events`, `agent_workflows`, `agent_executions`, `recovery_recommendations`, `approval_decisions`)**: Persists ingested events, orchestrator workflows, and recommendation decisions.

## 4. Concurrency & PostgreSQL Note
- Stock reservations (`orders.py`), distributor stock acceptance (`distributors.py`), PO receipts (`replenishment.py`), and partial shipment receipts (`reconciliation.py`) use atomic conditional SQL `UPDATE` statements inside database transactions so overselling is prevented on both SQLite and PostgreSQL.
- **Important:** All automated migration and concurrency tests in Phases 2–11 ran against **SQLite (`PRAGMA foreign_keys=ON`)**. Live PostgreSQL row-locking (`SELECT ... FOR UPDATE`) and production concurrency behaviour remain **unverified** until executed against an actual PostgreSQL instance.
