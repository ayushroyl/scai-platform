# Agentic AI & Decision Intelligence Module (`agentic_ai/`)

## 1. Overview
Multi-agent orchestration and decision-support module for **scai-platform**, connecting Member 2's six ML/OR modules to Member 1's FastAPI backend and Member 4's React frontend.

## 2. Folder Structure
- `schemas/` — Pydantic contracts (`SupplyChainEvent`, `AgentTask`, `AgentResponse`, `ImpactReport`, `RecoveryPlan`, `ApprovalRequestRecord`).
- `adapters/` — Cached singleton adapters wrapping Member 2's ML/OR modules (`demand_adapter.py`, `shipment_adapter.py`, `supplier_adapter.py`, `inventory_adapter.py`, `routing_adapter.py`, `anomaly_adapter.py`).
- `agents/` — `ShipmentAgent`, `InventoryAgent`, `SupplierAgent`, `DistributionAgent`, `ImpactAnalysisAgent`, `RecoveryPlanningAgent`, plus `BaseAgent` (timeouts & error isolation).
- `services/` — `impact_analysis.py` (NetworkX dependency graph), `recovery_scoring.py` (multi-criteria ranker), `approval_service.py` (human-in-the-loop guard), `event_ingestion.py` (validation & idempotency).
- `orchestrator/` — `AgentOrchestrator`, `TaskDispatcher`, `WorkflowState`, and FastAPI `api_router.py`.
- `tests/` — 17 unit & end-to-end integration tests.
- `docs/` — [architecture.md](docs/architecture.md), [integration_contracts.md](docs/integration_contracts.md), [example_workflows.md](docs/example_workflows.md).

## 3. Setup & Running Tests
Using the shared Python virtual environment (`data-science/.venv`):
```powershell
cd scai-platform
.\data-science\.venv\Scripts\pip.exe install -r agentic_ai\requirements.txt
.\data-science\.venv\Scripts\python.exe -m pytest agentic_ai/tests -v
```
