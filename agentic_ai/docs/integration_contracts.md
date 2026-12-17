# Integration Contracts — Member 3 (`agentic_ai/`)

## 1. Member 1 (Backend — FastAPI)
Mount `agentic_ai.orchestrator.api_router.router` in `backend/app/main.py`:
```python
from agentic_ai.orchestrator.api_router import router as agentic_router
app.include_router(agentic_router)
```
Exposed endpoints:
- `POST /api/events` — Ingests `SupplyChainEvent`, runs the multi-agent workflow, returns consolidated workflow & pending approval request.
- `GET /api/workflows/{workflow_id}` — Returns full `WorkflowState` and audit log.
- `GET /api/agents` — Returns agent roster and recent execution logs.
- `GET /api/recommendations` — Returns human-approval queue items.
- `POST /api/recommendations/{recommendation_id}/decision` — Records `approve` / `reject` with note and timestamp.

## 2. Member 2 (Data Science / ML)
Consumed directly via `agentic_ai/adapters/`:
- `data-science/inference/demand_inference.py` (`DemandForecastPredictor`)
- `data-science/inference/shipment_inference.py` (`ShipmentDelayPredictor`)
- `data-science/inference/supplier_inference.py` (`SupplierReliabilityService`)
- `data-science/src/inventory_optimisation/inventory_engine.py` (`compute_eoq`, `compute_safety_stock`, `compute_reorder_point`, `estimate_stockout_risk`)
- `data-science/src/route_optimisation/vrp_solver.py` (`generate_synthetic_routing_scenario`, `solve_vrp_ortools`)
- `data-science/models/anomaly_detection/shipment_order_anomaly_detector.joblib`

## 3. Member 4 (Frontend — React)
Aligned with `frontend/src/services/agentService.js` and `recommendationService.js`:
- `GET /api/agents` returns `{ "agents": [...], "logs": [...] }`.
- `GET /api/recommendations` returns items with `id`, `title`, `reason`, `expectedBenefits`, `risksAndCaveats`, `status` (`Pending` | `Approved` | `Rejected`), `decisionNote`, `decidedAt`, `simulatedExecutionOnly`, `executionOutcome`.
- `POST /api/recommendations/{id}/decision` accepts `{ "decision": "approve" | "reject", "note": "..." }`.
