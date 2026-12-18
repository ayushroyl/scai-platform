# Phase 7: Intelligent Shipment Reconciliation and Goods Receipt Management

## 1. Overview
Phase 7 implements an auditable, concurrency-safe dispatch manifest, partial goods receipt, inventory credit, and discrepancy investigation workflow for `scai-platform`.

## 2. Core Business & Accounting Rules
- **Reconciliation Balance Equation:**
  `Missing Quantity = Loaded Quantity - Good Received Quantity - Damaged Received Quantity`
  Enforced at the database level via `ck_recon_balance` (`total_good_received + total_damaged_received + remaining_qty + missing_qty = loaded_qty`).
- **Dispatched Is Not Received:** Finalizing a `ShipmentManifest` records `loaded_qty` in `DISPATCHED` status without crediting receiving warehouse inventory.
- **Usable Inventory Credit Only:** `record_goods_receipt(...)` credits **only** `good_received_qty` to `Inventory.available_stock` and records an auditable `InventoryTransaction` (`transaction_type="IN"`, `shipment_id=None` to respect `uq_shipment_transaction` across partial checkpoints). Damaged, rejected, and missing quantities are **never** added to usable stock.
- **Partial Receipts:** Unreceived quantities remain in `remaining_qty` (`PARTIALLY_RECEIVED`) until either `remaining_qty == 0` or `finalize_reconciliation=True` classifies unreceived units as `missing_qty` (`DISCREPANCY_DETECTED`).
- **Non-Destructive Reversal:** `reverse_or_correct_receipt(...)` marks a receipt `REVERSED`, creates a compensating `InventoryTransaction` (`transaction_type="OUT"`), deducts previously credited stock, and recalculates `ShipmentReconciliation`. Historical records are never deleted.
- **Evidence-First Discrepancy Handling:** Missing goods are never automatically attributed to theft; operators record verified root causes and evidence references through `PATCH /api/reconciliation/records/{recon_id}/investigate`.

## 3. Database & Alembic Migration
- **Models (`backend/app/models/reconciliation.py`):**
  - `ShipmentManifest` & `ShipmentManifestLine` (supports multi-product manifests, immutable finalized snapshot, excess-dispatch guard unless `allow_excess_override=True`).
  - `ShipmentReceipt` (idempotent via `idempotency_key`, supports partial checkpoints and `REVERSED` status).
  - `ShipmentReconciliation` (tracks `loaded_qty`, `total_good_received`, `total_damaged_received`, `remaining_qty`, `missing_qty`, `investigation_status`, `discrepancy_type`, `severity_level`, `root_cause`, `disruption_id`, `assigned_operator_id`).
- **Migration:** `backend/alembic/versions/d4e5f6a7b8c9_phase7_reconciliation.py` (`down_revision = "c3d4e5f6a7b8"`).

## 4. Backend APIs (`backend/app/api/reconciliation.py`)
All operator endpoints enforce `writer` (`operator` / `admin`) RBAC:
- `GET /api/reconciliation/overview` — KPI summary (manifests, loaded, good, damaged, missing, discrepancy rate %).
- `GET /api/reconciliation/metrics` — Counts by `investigation_status` and `discrepancy_type`, plus top discrepancies.
- `POST /api/reconciliation/manifests` — Create finalized dispatch manifest (single-product or multi-product `lines`).
- `GET /api/reconciliation/manifests` & `GET /api/reconciliation/manifests/{manifest_id}` — List and inspect manifests.
- `POST /api/reconciliation/receipts` — Record idempotent goods receipt checkpoint.
- `POST /api/reconciliation/receipts/{receipt_id}/reverse` — Reverse receipt via compensating `OUT` transaction.
- `GET /api/reconciliation/records` & `GET /api/reconciliation/records/{recon_id}` — List/inspect reconciliation records.
- `PATCH /api/reconciliation/records/{recon_id}/investigate` — Assign operator, update `investigation_status`, `root_cause`, `investigation_notes`, and `evidence_reference`.

## 5. Agentic AI & Frontend Integration
- **Agentic AI (`agentic_ai/agents/shipment_agent.py`):** `ShipmentAgent` inspects `reconciliation` / `receipt_discrepancy` context in `task.payload`, flags `missing_qty` and `damaged_received_qty` findings, attaches `ShipmentReconciliation` evidence, and escalates.
- **Frontend (`frontend/src/pages/ShipmentReconciliation.jsx`, `frontend/src/services/reconciliationService.js`):** Mounted at `/reconciliation` in `App.jsx` and `Sidebar.jsx` with KPI cards, manifest creation, dynamic goods receipt entry, reconciliation ledger filtering, receipt reversal, and discrepancy investigation.

## 6. Known Limitations
- PostgreSQL (`psql`) is not installed in the local Windows environment; concurrency and migration tests are verified against SQLite (`PRAGMA foreign_keys=ON`). Live PostgreSQL verification remains required before production deployment.
