# SCAI Platform — Project Architecture

## 1. High-Level Architecture
**SCAI (Smart Cognitive AI Supply Chain Platform)** is a modular, full-stack supply-chain intelligence and resilience platform composed of four integrated subsystems inside a single monorepo:

1. **Frontend (`frontend/`)**: React 18 + Vite 6 single-page application with Tailwind CSS, Recharts, Leaflet maps, lazy-loaded route splitting, `PermissionGuard` role routing (`admin`, `operator`, `distributor`, `customer`, `viewer`), and a shared singleton WebSocket hub (`websocketService.js`).
2. **Backend (`backend/`)**: FastAPI REST & WebSocket server using SQLAlchemy 2.x ORM, Alembic migrations (`2a13af6792e8` through `f6a7b8c9d0e1`), Argon2 password hashing, JWT bearer authentication, RBAC (`current_user`, `writer`, `admin_only`), and two background daemon schedulers (`ReplenishmentMonitorScheduler` and `IdleTrainingScheduler`).
3. **Database Layer**: Target PostgreSQL (`postgresql+psycopg`) for production deployments and SQLite (`sqlite:///./scai_local.db`, `PRAGMA foreign_keys=ON`) for local development and automated test execution. *(Note: Live PostgreSQL verification has not yet been executed; see `docs/testing_and_verification.md`.)*
4. **Data Science & ML Layer (`data-science/`)**: Six analytical/ML/OR capabilities — XGBoost demand forecasting, RandomForest shipment delay prediction, deterministic supplier reliability scoring, EOQ/ROP/Safety Stock/ABC-XYZ inventory optimisation, OR-Tools VRPTW route optimisation, and Isolation Forest/LOF/Modified Z-Score anomaly detection — with isolated candidate artifacts in `data-science/model_registry/`.
5. **Agentic AI Layer (`agentic_ai/`)**: Event-driven `AgentOrchestrator` coordinating six specialised agents (`ShipmentAgent`, `InventoryAgent`, `SupplierAgent`, `DistributionAgent`, `ImpactAnalysisAgent`, `RecoveryPlanningAgent`) via typed adapters and human-in-the-loop approval gates.

```mermaid
flowchart TB
    subgraph Client["Frontend (React 18 + Vite + Tailwind)"]
        UI["4 Role Experiences: Admin/Exec, Operator, Distributor, Customer"]
        WSClient["Singleton WebSocket Hub (/ws/events)"]
        Bell["Header Notification Bell & /notifications"]
    end

    subgraph API["Backend (FastAPI + Uvicorn)"]
        Auth["JWT + Argon2 + RBAC + Login Rate Limiter"]
        Routers["REST Routers: orders, distributors, replenishment, disruptions, reconciliation, notifications, ml_lifecycle, agentic, shipments, operations"]
        WSSrv["User-Scoped WebSocket Manager (/ws/events, /ws/shipments)"]
        Sched["Background Daemons: ReplenishmentMonitorScheduler & IdleTrainingScheduler"]
    end

    subgraph DB["Persistence (SQLAlchemy + Alembic)"]
        SQL["PostgreSQL (Target) / SQLite (Local Dev & Test)"]
    end

    subgraph AI["Agentic AI & Data Science"]
        Orch["AgentOrchestrator + 6 Specialised Agents"]
        Adapters["ML & OR Adapters (Cache-Reloaded on Promotion/Rollback)"]
        Models["Trained Artifacts (models/) & Candidate Registry (model_registry/)"]
    end

    UI -->|HTTPS REST + JWT| Auth --> Routers
    WSClient <-->|Authenticated WS| WSSrv
    Routers <--> SQL
    Sched <--> SQL
    Routers --> Orch
    Orch --> Adapters --> Models
    Routers --> WSSrv
```

## 2. System Data Flow (Synchronous vs. Scheduled/Asynchronous)
- **Synchronous Request Path:**
  `User (Customer / Operator / Distributor / Admin)` → `React Frontend` → `FastAPI Endpoint` → `JWT & RBAC Validation` → `Business Service (orders, distributors, disruptions, reconciliation, ml_lifecycle)` → `Atomic SQL Transaction` → `Persisted CustomerNotification` → `JSON HTTP Response`.
- **Near-Real-Time Push (Asynchronous):**
  Persisted `CustomerNotification` rows trigger `dispatch_ws_notification(user_id, ...)` to push frames over `/ws/events` to active authenticated sessions of that recipient. Missed notifications are fetched via `GET /api/notifications` upon reconnect.
- **Scheduled Background Loops:**
  - `ReplenishmentMonitorScheduler`: Evaluates inventory against ROP/forecasts at configurable intervals without auto-approving purchase orders.
  - `IdleTrainingScheduler`: Checks configured time window (`00:00–04:00` default), CPU/RAM thresholds (`<40%` CPU, `<70%` RAM), and minimum idle duration before launching candidate training.

## 3. Project Directory Structure
```text
scai-platform/
├── README.md
├── agentic_ai/
│   ├── adapters/           # Typed bridges to data-science predictors & OR solvers
│   ├── agents/             # 6 specialised agents + BaseAgent
│   ├── orchestrator/       # AgentOrchestrator
│   ├── schemas/            # Pydantic event, task, response, recovery schemas
│   ├── services/           # Event ingestion, impact analysis, recovery scoring, approval
│   └── tests/              # 17 agentic pytest checks
├── backend/
│   ├── alembic/versions/   # 9 Alembic migrations (cp1 -> phase9)
│   ├── app/
│   │   ├── api/            # FastAPI routers
│   │   ├── core/           # Config, JWT/Argon2 security, RBAC
│   │   ├── db/             # SQLAlchemy engine & SessionLocal
│   │   ├── models/         # SQLAlchemy ORM models
│   │   └── services/       # Business logic, schedulers, WebSocket, notifications, MLOps
│   └── tests/              # 40 backend integration, security & concurrency tests
├── data-science/
│   ├── datasets/           # M5, DataCo, Olist, and custom/ (7 operational CSVs)
│   ├── inference/          # Demand, Shipment, Supplier predictors
│   ├── model_registry/     # Isolated candidate artifacts + SHA-256 baseline backups
│   ├── models/             # Active deployed model artifacts
│   ├── src/                # Preprocessing, feature engineering, optimisation, anomaly detection
│   └── tests/              # 34 data-science pytest checks
├── docs/                   # Consolidated technical, API, user, security & academic docs
└── frontend/
    └── src/
        ├── components/     # Navbar, Sidebar, PermissionGuard, MLLifecyclePanel, CalamityRecoveryPanel
        ├── context/        # AuthContext
        ├── pages/          # 17 lazy-loaded React pages
        └── services/       # Axios API clients & singleton websocketService
```
