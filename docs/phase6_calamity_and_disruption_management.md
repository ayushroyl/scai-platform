# SCAI Platform — Phase 6: Calamity & Disruption Management with Recovery Orchestration

> **Backend Service:** `backend/app/services/disruptions.py`  
> **FastAPI Router:** `backend/app/api/disruptions.py`  
> **Alembic Migration:** `c3d4e5f6a7b8_phase6_disruption_recovery.py`  
> **Frontend UI:** `frontend/src/components/CalamityRecoveryPanel.jsx` inside `DisruptionManagement.jsx`

---

## 1. Disruption Event Lifecycle & Sources
- Supports 20 transportation, shipment/cargo, and supply-side disruption types.
- Initial reports enter `REPORTED` (`verification_status='REPORTED'`, `confirmed_damage_qty=0`, `confirmed_missing_qty=0`) with `idempotency_key` deduplication.
- Lifecycle states: `REPORTED -> UNDER_INVESTIGATION -> VERIFIED -> ANALYSING -> RECOVERY_PLANNING -> AWAITING_APPROVAL -> RECOVERY_APPROVED -> RECOVERY_IN_PROGRESS -> RESOLVED -> CLOSED / REJECTED`.
- Simulated events are explicitly flagged (`is_synthetic=True`).

---

## 2. Impact Analysis & Affected Entity Identification
- Traverses verified `Shipment`, `CustomerOrder`, `CustomerOrderItem`, and `Warehouse` foreign keys plus Haversine proximity (`<= 150 km`) only when verified coordinates exist (explicitly flagging `uncertain_route_impact=True` when coordinates are missing).
- Uses NetworkX `DiGraph` for dependency edges and detects overlapping disruptions on the same shipment without double-counting.

---

## 3. Recovery Planning, Scoring & Human Approval
- Generates and ranks multiple alternatives (`WAIT_MONITOR`, `REROUTE_OR_TOOLS` with synthetic-matrix labelling, `BACKUP_DISTRIBUTOR_FULL`/`PARTIAL` via Phase 4 discovery, `WAREHOUSE_TRANSFER`) using deterministic weights (`demand_recovered=0.40`, `recovery_speed=0.25`, `reliability=0.20`, `cost_efficiency=0.15`).
- Human approval (`POST /api/recovery/plans/{id}/approve`) uses conditional SQL `UPDATE ... WHERE approval_status = 'PENDING'`; execution (`POST /api/recovery/plans/{id}/execute`) reserves backup stock atomically and records `PARTIAL` vs. `COMPLETED` separately in `recovery_executions`.

---

## 4. Known Limitations & PostgreSQL Status
- Local verification ran against SQLite (`PRAGMA foreign_keys=ON`); live PostgreSQL row-locking concurrency remains unverified until executed against a live PostgreSQL server.
- Notification delivery over WebSockets and external email/SMS belong to Phase 8.
