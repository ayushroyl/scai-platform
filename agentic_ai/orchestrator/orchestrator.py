"""Central AgentOrchestrator coordinating disruption workflows and human approvals."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from agentic_ai.adapters.base import get_agentic_logger
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.agents.distribution_agent import DistributionAgent
from agentic_ai.agents.impact_analysis_agent import ImpactAnalysisAgent
from agentic_ai.agents.inventory_agent import InventoryAgent
from agentic_ai.agents.recovery_planning_agent import RecoveryPlanningAgent
from agentic_ai.agents.shipment_agent import ShipmentAgent
from agentic_ai.agents.supplier_agent import SupplierAgent
from agentic_ai.orchestrator.task_dispatcher import TaskDispatcher
from agentic_ai.orchestrator.workflow_state import WorkflowState
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask
from agentic_ai.schemas.events import SupplyChainEvent
from agentic_ai.services.approval_service import HumanApprovalService
from agentic_ai.services.event_ingestion import EventIngestionService

logger = get_agentic_logger(__name__)


class AgentOrchestrator:
    """Coordinates specialist agents, conflict resolution, recovery planning, and approvals."""

    def __init__(
        self,
        agents: dict[str, BaseAgent] | None = None,
        approval_service: HumanApprovalService | None = None,
        ingestion_service: EventIngestionService | None = None,
        agent_timeout_sec: float = 15.0,
        max_retries: int = 1,
    ) -> None:
        default_agents: dict[str, BaseAgent] = {
            "shipment_agent": ShipmentAgent(),
            "inventory_agent": InventoryAgent(),
            "supplier_agent": SupplierAgent(),
            "distribution_agent": DistributionAgent(),
            "impact_analysis_agent": ImpactAnalysisAgent(),
            "recovery_planning_agent": RecoveryPlanningAgent(),
        }
        self.agents = agents or default_agents
        self.dispatcher = TaskDispatcher(
            agents=self.agents,
            max_retries=max_retries,
            default_timeout_sec=agent_timeout_sec,
        )
        self.approval_service = approval_service or HumanApprovalService()
        self.ingestion_service = ingestion_service or EventIngestionService()
        self.workflows: dict[str, WorkflowState] = {}
        self.agent_timeout_sec = agent_timeout_sec

    def _resolve_conflicts(
        self,
        state: WorkflowState,
        responses: dict[str, AgentResponse],
    ) -> None:
        """Detect and resolve conflicting recommendations across specialist agents."""
        ship = responses.get("shipment_agent")
        inv = responses.get("inventory_agent")
        sup = responses.get("supplier_agent")

        if ship and inv and ship.status == "success" and inv.status == "success":
            ship_escalated = bool(ship.structured_data.get("escalated"))
            inv_reorder = bool(inv.structured_data.get("reorder_triggered"))
            if ship_escalated and not inv_reorder:
                state.conflicts_detected.append(
                    "ShipmentAgent escalated inbound delay risk while InventoryAgent reported adequate stock."
                )
                state.conflict_resolution_notes.append(
                    "Resolution: Prioritise distribution rerouting and order schedule adjustment "
                    "over emergency procurement to avoid unnecessary holding costs."
                )

        if ship and sup and ship.status == "success" and sup.status == "success":
            ship_high = ship.risk_level in ("high", "critical")
            sup_low = sup.risk_level == "low"
            if ship_high and sup_low:
                state.conflicts_detected.append(
                    "ShipmentAgent flagged high transit delay risk while SupplierAgent rated seller LOW risk."
                )
                state.conflict_resolution_notes.append(
                    "Resolution: Attribute risk primarily to carrier/shipping-mode transit rather "
                    "than seller unreliability; favour rerouting over supplier replacement."
                )

    def handle_event(self, raw_event: dict[str, Any] | SupplyChainEvent) -> dict[str, Any]:
        """Ingest event, orchestrate specialist agents, plan recovery, and request approval."""
        event, is_duplicate = self.ingestion_service.ingest(raw_event)
        if is_duplicate:
            cached = self.ingestion_service.get_cached_result(event)
            if cached is not None:
                logger.info("Idempotent replay for event=%s", event.event_id)
                return {**cached, "duplicate_event_ignored": True}

        wf_id = f"WF-{uuid4().hex[:8].upper()}"
        state = WorkflowState(
            workflow_id=wf_id,
            event_id=event.event_id,
            event_type=event.event_type,
            is_simulated_event=event.is_simulated,
            status="running",
        )
        state.add_log(
            f"Workflow created for event={event.event_id} type={event.event_type} "
            f"(simulated={event.is_simulated})."
        )

        # 1. Dispatch domain specialist agents
        target_agents = self.dispatcher.select_agents_for_event(event.event_type)
        context_data: dict[str, Any] = {}

        for agent_name in target_agents:
            task = AgentTask(
                event_id=event.event_id,
                event_type=event.event_type,
                target_agent=agent_name,
                payload=event.payload,
                context=context_data,
                timeout_seconds=self.agent_timeout_sec,
            )
            resp = self.dispatcher.dispatch(agent_name, task)
            state.dispatched_agents.append(agent_name)
            state.agent_responses[agent_name] = resp
            context_data[agent_name] = resp.structured_data
            state.add_log(
                f"Agent '{agent_name}' completed with status={resp.status}, risk={resp.risk_level}."
            )

        # 2. Resolve cross-agent conflicts
        self._resolve_conflicts(state, state.agent_responses)
        if state.conflicts_detected:
            for note in state.conflict_resolution_notes:
                state.add_log(note)

        # 3. Impact Analysis Agent
        impact_task = AgentTask(
            event_id=event.event_id,
            event_type=event.event_type,
            target_agent="impact_analysis_agent",
            payload=event.payload,
            context=context_data,
            timeout_seconds=self.agent_timeout_sec,
        )
        impact_resp = self.dispatcher.dispatch("impact_analysis_agent", impact_task)
        state.dispatched_agents.append("impact_analysis_agent")
        state.agent_responses["impact_analysis_agent"] = impact_resp
        state.impact_report = impact_resp.structured_data
        context_data["impact_analysis_agent"] = impact_resp.structured_data
        state.add_log(
            f"Impact analysis completed (scope_score={impact_resp.structured_data.get('impact_scope_score')})."
        )

        # 4. Recovery Planning Agent
        recovery_task = AgentTask(
            event_id=event.event_id,
            event_type=event.event_type,
            target_agent="recovery_planning_agent",
            payload=event.payload,
            context=context_data,
            timeout_seconds=self.agent_timeout_sec,
        )
        recovery_resp = self.dispatcher.dispatch("recovery_planning_agent", recovery_task)
        state.dispatched_agents.append("recovery_planning_agent")
        state.agent_responses["recovery_planning_agent"] = recovery_resp
        state.recovery_plan = recovery_resp.structured_data
        state.add_log("Recovery planning ranked candidate strategies.")

        # 5. Create Human Approval request (never execute consequential action autonomously)
        from agentic_ai.schemas.recovery import RecoveryPlan

        plan_obj = RecoveryPlan(**recovery_resp.structured_data)
        approval_req = self.approval_service.create_approval_request(
            workflow_id=wf_id,
            event_id=event.event_id,
            plan=plan_obj,
        )
        state.recommendation_id = approval_req.id
        state.status = "awaiting_human_approval"
        state.add_log(
            f"Created Pending human approval request '{approval_req.id}' for strategy '{approval_req.strategy_id}'."
        )

        self.workflows[wf_id] = state

        consolidated = {
            "workflow_id": wf_id,
            "event_id": event.event_id,
            "event_type": event.event_type,
            "is_simulated_event": event.is_simulated,
            "status": state.status,
            "duplicate_event_ignored": False,
            "dispatched_agents": state.dispatched_agents,
            "agent_responses": {
                k: v.model_dump() for k, v in state.agent_responses.items()
            },
            "conflicts_detected": state.conflicts_detected,
            "conflict_resolution_notes": state.conflict_resolution_notes,
            "impact_report": state.impact_report,
            "recovery_plan": state.recovery_plan,
            "approval_request": approval_req.model_dump(),
            "audit_log": state.audit_log,
        }
        self.ingestion_service.mark_processed(event, consolidated)
        return consolidated

    def submit_human_decision(
        self,
        recommendation_id: str,
        decision: str,
        note: str = "",
        decided_by: str = "operations_manager",
    ) -> dict[str, Any]:
        """Record human approval or rejection and update linked workflow status."""
        rec = self.approval_service.decide(
            recommendation_id=recommendation_id,
            decision=decision,
            note=note,
            decided_by=decided_by,
        )
        wf = self.workflows.get(rec.workflow_id)
        if wf is not None:
            wf.status = "approved_and_logged" if rec.status == "Approved" else "rejected"
            wf.add_log(
                f"Human decision '{rec.status}' recorded by '{decided_by}' (note='{note}')."
            )
        return rec.model_dump()

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        if workflow_id not in self.workflows:
            raise KeyError(f"Unknown workflow_id '{workflow_id}'.")
        return self.workflows[workflow_id].model_dump()

    def list_agent_status(self) -> dict[str, Any]:
        """Return agent roster & recent workflow logs formatted for Member 4's UI."""
        logs: list[str] = []
        for wf in list(self.workflows.values())[-10:]:
            logs.extend(wf.audit_log[-5:])
        return {
            "agents": [
                {"id": name, "name": name.replace("_", " ").title(), "status": "active"}
                for name in self.agents.keys()
            ],
            "logs": logs,
        }
