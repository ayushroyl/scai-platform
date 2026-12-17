# Agentic AI Architecture (`agentic_ai/`)

## 1. System Overview
The **Agentic AI & Decision Intelligence** module connects Member 2's trained ML and OR-Tools modules with Member 1's FastAPI backend and Member 4's React dashboards through deterministic orchestration, typed Pydantic contracts, and human-in-the-loop approval guardrails.

```text
Incoming Event (SupplyChainEvent)
        │
        ▼
EventIngestionService (validation + simulated flag + idempotency key)
        │
        ▼
AgentOrchestrator (WorkflowState + TaskDispatcher with timeout & retry)
   ├──► ShipmentAgent ──────► ShipmentAdapter + AnomalyAdapter (Member 2)
   ├──► InventoryAgent ─────► InventoryAdapter + DemandAdapter (Member 2)
   ├──► SupplierAgent ──────► SupplierAdapter (Member 2 Olist scores)
   ├──► DistributionAgent ──► RoutingAdapter (Member 2 OR-Tools VRPTW)
   ├──► Conflict Resolution (explicit cross-agent rule checks)
   ├──► ImpactAnalysisAgent ► NetworkX Dependency Graph (verified IDs only)
   └──► RecoveryPlanningAgent ► Multi-Criteria Deterministic Scorer
        │
        ▼
HumanApprovalService (Pending -> Approved/Rejected + Audit Trail)
```

## 2. Design Principles
- **Zero Duplication of ML:** All forecasts, delay predictions, supplier scores, inventory formulas, VRP routing, and anomaly scores are invoked via cached singleton adapters in `agentic_ai/adapters/`.
- **No Unfounded LLM Hallucinations:** Decisions and strategy rankings are computed by deterministic rules, verified ML outputs, and explicit scoring weights (`delay_reduction=0.30`, `service_impact=0.25`, `stockout_mitigation=0.25`, `cost_efficiency=0.10`, `operational_feasibility=0.10`).
- **Transparency & Synthetic Labeling:** Every `AgentResponse` includes `DataQualityInfo` (`synthetic_data_used`, `historical_data_used`, `missing_fields`, `notes`).
- **Human-in-the-Loop Safety:** `HumanApprovalService` blocks execution (`ApprovalGuardError`) until an operator explicitly approves; approved actions log simulated execution outcomes without modifying external systems or finances.
