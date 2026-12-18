# SCAI Platform — Agentic AI Architecture

## 1. Overview
The `agentic_ai/` module provides structured multi-agent decision intelligence on top of deterministic business rules and Member 2's ML/OR models. Agents **never** execute consequential real-world actions (dispatches, PO creation, stock transfers, or model promotions) autonomously; all recovery recommendations pass through human-in-the-loop approval.

## 2. Core Components
- **Schemas (`agentic_ai/schemas/`):** Pydantic models for `SupplyChainEvent`, `AgentTask`, `AgentResponse`, `ImpactAssessment`, `RecoveryStrategy`, and `ApprovalDecision`. Synthetic event sources are automatically labelled `is_simulated = True`.
- **BaseAgent (`agentic_ai/agents/base_agent.py`):** Executes agent tasks with configurable timeouts using `ThreadPoolExecutor` (`shutdown(wait=False, cancel_futures=True)` on timeout) and returns structured `AgentResponse` objects.
- **Adapters (`agentic_ai/adapters/`):**
  - `DemandAdapter` → `DemandForecastPredictor`
  - `ShipmentAdapter` → `ShipmentDelayPredictor`
  - `SupplierAdapter` → `SupplierReliabilityService`
  - `InventoryAdapter` → Inventory optimisation + `DemandAdapter` (flags synthetic stock when live stock is absent; preserves caller-provided lead times)
  - `RoutingAdapter` → OR-Tools VRPTW (explicitly marks synthetic road data)
  - `AnomalyAdapter` → Saved Isolation Forest bundles
- **AgentOrchestrator (`agentic_ai/orchestrator/`):** Ingests idempotent `SupplyChainEvent` payloads, routes tasks to relevant agents, aggregates evidence, resolves conflicts, invokes impact & recovery scoring, and persists workflow records.

## 3. The Six Specialised Agents
1. **ShipmentAgent (`shipment_agent.py`):** Evaluates delay probability/duration via `ShipmentAdapter`, scores anomalies when actual shipping duration is present, surfaces calamity verification status (`REPORTED` vs `CONFIRMED`) and Phase 7 `ShipmentReconciliation` discrepancies (`missing_qty`, `damaged_received_qty`), and flags escalation.
2. **InventoryAgent (`inventory_agent.py`):** Calls `InventoryAdapter` & `DemandAdapter` to assess stockout risk, EOQ, safety stock, and reorder triggers over the requested horizon.
3. **SupplierAgent (`supplier_agent.py`):** Evaluates supplier reliability via `SupplierAdapter` and filters alternative suppliers strictly to higher-scoring candidates (`supplier_score > evaluated_supplier_score`).
4. **DistributionAgent (`distribution_agent.py`):** Evaluates rerouting feasibility and cost/distance trade-offs via `RoutingAdapter`.
5. **ImpactAnalysisAgent (`impact_analysis_agent.py`):** Quantifies affected orders, shipments, and estimated revenue/fulfilment impact.
6. **RecoveryPlanningAgent (`recovery_planning_agent.py`):** Scores recovery options (`recovery_scoring.py`, requiring verified routing evidence for combined strategies) and emits ranked recommendations requiring human approval (`approval_service.py` enforces `PENDING -> APPROVED/REJECTED` transitions only).

## 4. Calamity-Driven Recovery Sequence
```mermaid
sequenceDiagram
    participant Op as Operator
    participant API as FastAPI (/api/disruptions)
    participant Orch as AgentOrchestrator
    participant Agents as Shipment / Impact / Distribution / Recovery Agents
    participant DB as SQLAlchemy DB

    Op->>API: POST /disruptions/incidents (REPORTED)
    API->>DB: Persist DisruptionEvent (idempotent)
    Op->>API: POST /disruptions/incidents/{id}/verify (CONFIRMED)
    API->>Orch: Dispatch event & run impact/recovery analysis
    Orch->>Agents: Evaluate delay, affected orders, backup distributors
    Agents-->>Orch: Ranked RecoveryPlanOptions + evidence
    API->>DB: Persist RecoveryPlanOptions (approval_status=PENDING)
    Op->>API: POST /recovery/plans/{plan_id}/approve
    Op->>API: POST /recovery/plans/{plan_id}/execute (idempotency_key)
    API->>DB: Atomic backup stock reservation + notifications
```
