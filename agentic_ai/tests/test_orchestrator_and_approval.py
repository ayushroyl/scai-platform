"""Tests for orchestrator dispatch, conflict resolution, duplicate events, and human approval."""

from __future__ import annotations

import pytest

from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.agents.impact_analysis_agent import ImpactAnalysisAgent
from agentic_ai.agents.recovery_planning_agent import RecoveryPlanningAgent
from agentic_ai.orchestrator.orchestrator import AgentOrchestrator
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, RiskLevel
from agentic_ai.services.approval_service import ApprovalGuardError


class _StubAgent(BaseAgent):
    def __init__(self, name: str, risk: RiskLevel, data: dict) -> None:
        self.agent_name = name
        super().__init__()
        self._risk: RiskLevel = risk
        self._data = data

    def _execute(self, task: AgentTask) -> AgentResponse:
        return AgentResponse(
            agent_name=self.agent_name,
            status="success",
            event_id=task.event_id,
            risk_level=self._risk,
            structured_data=self._data,
        )


def _build_stub_orchestrator() -> AgentOrchestrator:
    agents: dict[str, BaseAgent] = {
        "shipment_agent": _StubAgent(
            "shipment_agent",
            "high",
            {"delay_probability": 0.82, "predicted_delay_days": 2.0, "escalated": True},
        ),
        "inventory_agent": _StubAgent(
            "inventory_agent",
            "low",
            {"ok": True, "reorder_triggered": False, "stockout_risk_score": 0.05, "forecast_daily_demand": 5.0},
        ),
        "supplier_agent": _StubAgent(
            "supplier_agent",
            "low",
            {"ok": True, "supplier": {"risk_category": "LOW"}, "alternatives": []},
        ),
        "distribution_agent": _StubAgent(
            "distribution_agent",
            "low",
            {"ok": True, "savings": {"distance_reduction_pct": 35.0, "cost_saved": 250.0}},
        ),
        "impact_analysis_agent": ImpactAnalysisAgent(),
        "recovery_planning_agent": RecoveryPlanningAgent(),
    }
    return AgentOrchestrator(agents=agents)


def test_orchestrator_conflict_resolution_and_duplicate_handling() -> None:
    orch = _build_stub_orchestrator()
    event = {
        "event_id": "EVT-CONFLICT-1",
        "event_type": "shipment_delayed",
        "payload": {"shipment_id": "SH-500", "product_id": "FOODS_1_001", "store_id": "CA_1"},
    }
    res1 = orch.handle_event(event)
    assert res1["duplicate_event_ignored"] is False
    assert len(res1["conflicts_detected"]) == 2
    assert res1["status"] == "awaiting_human_approval"

    # Duplicate event returns cached workflow without re-running
    res2 = orch.handle_event(event)
    assert res2["duplicate_event_ignored"] is True
    assert res2["workflow_id"] == res1["workflow_id"]


def test_human_approval_and_rejection_guard() -> None:
    orch = _build_stub_orchestrator()
    res = orch.handle_event(
        {
            "event_id": "EVT-APP-1",
            "event_type": "shipment_delayed",
            "payload": {"shipment_id": "SH-1"},
        }
    )
    rec_id = res["approval_request"]["id"]

    # Blocked before approval
    with pytest.raises(ApprovalGuardError):
        orch.approval_service.execute_if_approved(rec_id)

    # Approve -> allowed & recorded
    decided = orch.submit_human_decision(rec_id, "approve", note="Proceed with reroute")
    assert decided["status"] == "Approved"
    assert decided["execution_outcome"]["simulated"] is True
    outcome = orch.approval_service.execute_if_approved(rec_id)
    assert outcome["executed"] is True

    # Re-deciding an already approved recommendation must raise ValueError
    with pytest.raises(ValueError, match="already decided"):
        orch.submit_human_decision(rec_id, "reject", note="Too late")

    # Rejection on second workflow blocks execution
    res_rej = orch.handle_event(
        {
            "event_id": "EVT-REJ-1",
            "event_type": "shipment_delayed",
            "payload": {"shipment_id": "SH-2"},
        }
    )
    rec_rej_id = res_rej["approval_request"]["id"]
    decided_rej = orch.submit_human_decision(rec_rej_id, "reject", note="Carrier confirmed on-time")
    assert decided_rej["status"] == "Rejected"
    with pytest.raises(ApprovalGuardError):
        orch.approval_service.execute_if_approved(rec_rej_id)
