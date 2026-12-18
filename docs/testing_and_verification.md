# SCAI Platform — Testing & Verification Report

## 1. Consolidated Automated Test Results (Phase 11 Final Run)
All suites were executed locally on Windows (`Python 3.13.7` in `data-science/.venv`, **SQLite** with `PRAGMA foreign_keys=ON`):

| Suite | Command | Passed | Failed | Skipped | Warnings | Duration |
|---|---|---:|---:|---:|---:|---|
| **Backend (`backend/tests`)** | `pytest tests -v` | **40** | 0 | 0 | 4 | 148.31s |
| **Agentic AI (`agentic_ai/tests`)** | `pytest agentic_ai/tests -v` | **17** | 0 | 0 | 3 | 13.61s |
| **Data Science (`data-science/tests`)** | `pytest tests -v` | **34** | 0 | 0 | 4 | 7.22s |
| **Total Pytest** | — | **91** | **0** | **0** | **11** | — |
| **Frontend Build (`frontend/`)** | `vite build` | **Passed** | — | — | — | 8.51s |

## 2. Coverage Across Phases
- **Phases 1–2:** Custom dataset validation & reproducibility (`test_custom_datasets.py`), DB constraints, Alembic fresh migration (`test_phase2_models.py`).
- **Phases 3–5:** Atomic multi-warehouse order allocation & concurrency (`test_phase3_orders.py`), partner distributor atomic acceptance (`test_phase4_distributors.py`), replenishment EOQ/ROP & scheduler (`test_phase5_replenishment.py`).
- **Phases 6–7:** Disruption lifecycle, impact & partial recovery (`test_phase6_disruptions.py`), partial goods receipts (`1000 -> 930 good, 50 damaged, 20 missing`), compensating reversals & `ShipmentAgent` (`test_phase7_reconciliation.py`).
- **Phases 8–11:** Multi-role notifications, WebSocket isolation & retry (`test_phase8_notifications.py`), ML validation, PSI drift, idle scheduler, promotion & rollback (`test_phase9_model_lifecycle.py`), four-role E2E workflows (`test_phase10_e2e_roles.py`), real promoted/rollback `ShipmentDelayPredictor` inference & brute-force `429` throttling (`test_phase11_verification.py`).

## 3. Explicit Outstanding Verification Requirements
1. **PostgreSQL Not Tested:** PostgreSQL (`psql` / `psycopg2` / Docker daemon) was unavailable locally; SQLite concurrency tests do **not** prove PostgreSQL `SELECT ... FOR UPDATE` row-locking behaviour.
2. **Browser Viewport Testing Not Executed:** `playwright` is not installed in `.venv`; responsive layouts were verified via Vite production build, not live headless browser viewports.
3. **Multi-Worker State:** In-memory WebSocket queues, rate-limit counters, and scheduler threads are single-worker scoped.
4. **External Email / SMS:** Disabled by default (`NOT_CONFIGURED`); external failure/retry was tested via injected hooks without live SMTP/SMS calls.
