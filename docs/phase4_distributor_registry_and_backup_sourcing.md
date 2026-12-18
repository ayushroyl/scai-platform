# SCAI Platform — Phase 4: Partner Distributor Registry & Intelligent Backup Sourcing

> **Backend Service:** `backend/app/services/distributors.py`  
> **FastAPI Router:** `backend/app/api/distributors.py`  
> **Alembic Migration:** `a1b2c3d4e5f6_phase4_distributor_statuses.py`  
> **Frontend UI:** `frontend/src/pages/PartnerDistributors.jsx`, `frontend/src/services/distributorService.js`

---

## 1. Architecture & Workflow Diagram

```mermaid
flowchart LR
    A[Order Shortage / Emergency] --> B[discover_backup_distributors]
    B --> C[Rank ACTIVE Partners & Partial Plan]
    C --> D[create_sourcing_request: PENDING_APPROVAL]
    D --> E{Operator Decision}
    E -- Reject --> F[REJECTED]
    E -- Approve --> G[SENT_TO_DISTRIBUTOR]
    G --> H{Distributor Response}
    H -- Reject --> F
    H -- Accept Full/Partial --> I[Atomic Conditional UPDATE -> RESERVED]
    I -- Cancel --> J[Atomic Release -> CANCELLED]
```

---

## 2. Distributor Registry & Inventory Availability
- **Separation from Historical Benchmarks:** Operational `partner_distributors` remain completely separate from historical Olist marketplace sellers.
- **Availability Formula:** `available_stock = max(0, physical_stock - reserved_stock - damaged_stock)`.
- **Stale Stock Policy:** `is_distributor_stock_stale()` flags inventory unverified or older than `72` hours (`DEFAULT_STALE_HOURS = 72`), surfacing explicit warnings in discovery results.

---

## 3. Discovery, Ranking & Partial Sourcing
- Filters strictly to `partnership_status == "ACTIVE"` and `available_stock > 0`.
- Transparent score (`0–100`): Reliability (`reliability_score * 40`) + Freshness (`20` fresh / `5` stale) + Lead Time (`max(0, 20 - lead_time_days * 3)`) + Haversine Distance (`max(0, 20 - distance_km / 100)` when coordinates exist, or `10` neutral with explicit limitation note).
- Supports multi-distributor partial sourcing when no single partner covers `required_qty`.

---

## 4. Concurrent Reservation & RBAC Security
- `distributor_respond_sourcing_request()` reserves stock via conditional SQL `UPDATE` (`WHERE (physical_stock - reserved_stock - damaged_stock) >= :qty`) so simultaneous acceptances cannot oversell limited stock.
- `/api/distributors*` and `/api/sourcing*` require `writer` (`admin` | `operator`); `/api/distributor/me*` enforces `owner_user_id == user.id` so distributors only access their own profile, inventory, and sourcing requests.

---

## 5. Known Limitations
- Local tests ran against SQLite (`PRAGMA foreign_keys=ON`); live PostgreSQL row-locking concurrency remains unverified until executed against a live PostgreSQL instance.
- Automated email/SMS dispatch and live WebSocket notification push belong to Phase 8.
