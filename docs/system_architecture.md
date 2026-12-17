# System Architecture — SCAI Platform

## 1. End-to-End Architecture

```mermaid
flowchart TD
    UI["Frontend (React + Vite + Tailwind + Leaflet + Recharts)"]
    API["Backend API (FastAPI + JWT + Argon2 + RBAC)"]
    WS["WebSocket Hub (/ws/shipments, /ws/events)"]
    DB["PostgreSQL / SQLite (SQLAlchemy 2 + Alembic)"]
    ORCH["AgentOrchestrator (agentic_ai/)"]

    UI <-->|REST /api/*| API
    UI <-->|WebSocket| WS
    API <--> DB
    API --> WS
    API --> ORCH

    ORCH --> SA["ShipmentAgent"]
    ORCH --> IA["InventoryAgent"]
    ORCH --> SUP["SupplierAgent"]
    ORCH --> DA["DistributionAgent"]
    ORCH --> IMP["ImpactAnalysisAgent (NetworkX)"]
    ORCH --> REC["RecoveryPlanningAgent"]

    SA --> ML_SHP["RandomForest Shipment Delay + IsolationForest"]
    IA --> ML_DEM["XGBoost M5 Demand + EOQ / ROP / Safety Stock"]
    SUP --> ML_SUP["Olist Supplier Reliability Scorer (3,095 sellers)"]
    DA --> OR_VRP["Google OR-Tools VRPTW"]

    REC --> HITL["HumanApprovalService (Pending -> Approved / Rejected)"]
    HITL --> DB
```

## 2. Database Schema
- **Core Operational Tables:** `users`, `products`, `warehouses`, `inventory`, `inventory_transactions`, `shipments`, `shipment_events`
- **Agentic AI Persistence Tables:** `supply_chain_events` (idempotency-keyed), `agent_workflows`, `agent_executions`, `recovery_recommendations`, `approval_decisions`
- Managed via Alembic migrations (`2a13af6792e8` → `4b7e2f8c1d90`).
