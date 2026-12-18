# SCAI — Agentic AI-Based Predictive Supply Chain Intelligence and Resilience Platform
## Final Academic Project Report

### 1. Title
**SCAI — Agentic AI-Based Predictive Supply Chain Intelligence and Resilience Platform**

### 2. Abstract
Modern supply chains face compounding disruptions from demand volatility, carrier delays, warehouse stockouts, and unexpected transportation calamities. SCAI integrates predictive machine learning, deterministic operations research, transactional inventory control, and human-governed multi-agent orchestration into a unified web platform. Built with React 18, FastAPI, SQLAlchemy/Alembic, XGBoost, scikit-learn, and Google OR-Tools, the platform supports six role-based experiences (Administrator/Executive, Operator, Driver, Partner Distributor, Customer, and Viewer) while enforcing strict human approval for consequential recovery, replenishment, and model-promotion decisions.

### 3. Introduction & Problem Statement
Traditional supply-chain tools treat demand forecasting, shipment tracking, warehouse inventory, and partner sourcing as disconnected silos. When a shipment is delayed or damaged, operators lack automated cross-domain impact assessment and safe, auditable recovery workflows. SCAI addresses this fragmentation by unifying predictive analytics, transactional order/inventory management, partner distributor backup sourcing, goods receipt reconciliation, real-time notifications, and controlled ML lifecycle governance.

### 4. Objectives
1. Predict SKU-store demand (7/14/28-day horizons) and shipment delay risk/duration without post-delivery data leakage.
2. Enforce atomic, non-overselling inventory and backup distributor stock reservations.
3. Provide auditable shipment dispatch manifests and partial goods receipt reconciliation (`loaded = good + damaged + remaining + missing`).
4. Coordinate disruption impact analysis and ranked recovery plans through six specialised AI agents gated by human approval.
5. Deliver role-scoped notifications over authenticated WebSockets and govern ML retraining via an isolated candidate registry.

### 5. System Architecture & Technology Stack
- **Frontend:** React 18, Vite 6, Tailwind CSS, React Router v6, Recharts, Leaflet / React-Leaflet, Axios.
- **Backend:** FastAPI, Uvicorn, SQLAlchemy 2.x, Alembic, Argon2 (`argon2-cffi`), PyJWT, Pydantic v2.
- **Database:** PostgreSQL (target production) / SQLite (`scai_local.db` for local development & testing).
- **Data Science & Agentic AI:** Python 3.13, XGBoost, scikit-learn (`RandomForest`, `IsolationForest`, `LocalOutlierFactor`), Google OR-Tools (VRPTW), Pandas, NumPy, NetworkX.

### 6. Datasets, Preprocessing & Machine Learning Methodology
- **M5 Forecasting:** Historical daily retail sales (`sales_train_validation.csv`, `calendar.csv`, `sell_prices.csv`) preprocessed with chronological lag/rolling features; XGBoost achieved **MAE 2.0941**, **RMSE 4.3207**, **WMAPE 0.5293**, and **RMSSE 0.7741** on 28-day validation.
- **DataCo & Olist:** Pre-dispatch shipment features (`138,212` train / `34,553` test rows) trained `RandomForestClassifier` (**ROC-AUC 0.7794**, **F1 0.7098**) and `RandomForestRegressor` (**MAE 0.9598 days**); evaluated cross-dataset on Olist (`96,470` rows, **ROC-AUC 0.7087**).
- **Deterministic & OR Modules:** Supplier reliability scoring (Olist sellers kept distinct from operational partner distributors), EOQ/Safety Stock/ROP/ABC-XYZ inventory optimisation, and OR-Tools VRPTW routing (with explicitly labelled synthetic road-matrix assumptions).
- **Anomaly Detection:** Unsupervised Isolation Forest, LOF, and Modified Z-Score scoring.

### 7. Agentic AI & Business Workflows
Six specialised agents (`ShipmentAgent`, `InventoryAgent`, `SupplierAgent`, `DistributionAgent`, `ImpactAnalysisAgent`, `RecoveryPlanningAgent`) are orchestrated by `AgentOrchestrator` with timeout handling, evidence attachment, and mandatory human approval before recovery execution. Core workflows include Customer Order-to-Delivery, Intelligent Replenishment, Partner Distributor Backup Sourcing, Calamity Recovery, Shipment Reconciliation, Real-Time Notifications, and Idle-Time ML Retraining/Rollback.

### 8. Security, Testing & Experimental Results
- **Security:** Argon2 hashing, HS256 JWTs, 6-role RBAC (`admin`, `operator`, `driver`, `distributor`, `customer`, `viewer`) with fail-closed warehouse scoping (`assigned_warehouse_id`), ownership isolation across orders/shipments/notifications/WebSockets, `429` login rate limiting, parameterized SQL, and path-traversal checks.
- **Verification (Stages 0–7):** On SQLite (`PRAGMA foreign_keys=ON`), **115/115** automated pytest checks passed (`64` backend, `17` agentic AI, `34` data science), fresh Alembic migration (`2a13af6792e8 -> m3b4c5d6e7f8`) succeeded cleanly, and the Vite production build compiled (`2,161` modules).

### 9. Limitations & Future Enhancements
- **Limitations:** PostgreSQL is not installed in the local test environment, so live PostgreSQL row-locking (`SELECT FOR UPDATE`) and transaction-isolation tests remain unverified (SQLite tests do not prove PostgreSQL concurrency); headless browser automation, physical device GPS testing, external email/SMS gateways, and live traffic feeds were not executed; WebSocket queues, login rate-limit maps, and schedulers are single-worker in-memory.
- **Future Enhancements:** Run full CI verification against PostgreSQL + Playwright, add Redis pub/sub and PostgreSQL advisory locks for multi-worker scaling, and configure production SMTP/SMS gateways.

### 10. Conclusion & References
SCAI demonstrates an end-to-end, auditable, human-governed supply chain intelligence architecture combining predictive ML, operations research, and multi-agent decision support.
- **References:** M5 Forecasting Competition Dataset (Kaggle); DataCo Smart Supply Chain Dataset; Brazilian E-Commerce Public Dataset by Olist; FastAPI, SQLAlchemy, XGBoost, scikit-learn, and Google OR-Tools official documentation.
