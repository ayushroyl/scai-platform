"""Human-in-the-loop approval service with strict execution guardrails."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from agentic_ai.schemas.recovery import ApprovalRequestRecord, RecoveryPlan


class ApprovalGuardError(RuntimeError):
    """Raised when attempting to execute a consequential action without human approval."""


class HumanApprovalService:
    """Manages pending recovery recommendations, human decisions, and audit logs."""

    def __init__(self) -> None:
        self._records: dict[str, ApprovalRequestRecord] = {}

    def create_approval_request(
        self,
        workflow_id: str,
        event_id: str,
        plan: RecoveryPlan,
        risks_and_caveats: list[str] | None = None,
    ) -> ApprovalRequestRecord:
        """Create a Pending approval request for the top ranked recovery strategy."""
        top_strategy = next(
            (s for s in plan.strategies if s.strategy_id == plan.recommended_strategy_id),
            plan.strategies[0],
        )
        rec_id = f"REC-{uuid4().hex[:8].upper()}"
        record = ApprovalRequestRecord(
            id=rec_id,
            workflow_id=workflow_id,
            event_id=event_id,
            strategy_id=top_strategy.strategy_id,
            title=top_strategy.title,
            reason=plan.recommendation_rationale,
            expected_benefits=[
                f"Expected delay reduction: {top_strategy.criteria.expected_delay_reduction_days} days",
                f"Service impact score: {top_strategy.criteria.service_impact_score}/100",
                f"Post-action stockout risk: {top_strategy.criteria.stockout_risk_after_action:.1%}",
            ],
            risks_and_caveats=risks_and_caveats
            or [
                top_strategy.tradeoff_explanation,
                "Simulated recommendation only; no external PO or carrier mutation executed.",
            ],
            status="Pending",
            created_at_utc=datetime.now(timezone.utc).isoformat(),
            simulated_execution_only=True,
        )
        self._records[rec_id] = record
        return record

    def decide(
        self,
        recommendation_id: str,
        decision: str,
        note: str = "",
        decided_by: str = "operations_manager",
    ) -> ApprovalRequestRecord:
        """Record human approval or rejection with timestamp and optional note."""
        if recommendation_id not in self._records:
            raise KeyError(f"Unknown recommendation id '{recommendation_id}'.")
        norm = decision.strip().lower()
        if norm not in ("approve", "approved", "reject", "rejected"):
            raise ValueError("decision must be 'approve' or 'reject'.")

        rec = self._records[recommendation_id]
        if rec.status != "Pending":
            raise ValueError(
                f"Recommendation '{recommendation_id}' was already decided as '{rec.status}'."
            )
        now_iso = datetime.now(timezone.utc).isoformat()
        rec.status = "Approved" if norm.startswith("approve") else "Rejected"
        rec.decision_note = note
        rec.decided_by = decided_by
        rec.decided_at_utc = now_iso

        if rec.status == "Approved":
            rec.execution_outcome = {
                "executed": True,
                "simulated": True,
                "recorded_at_utc": now_iso,
                "message": (
                    f"Simulated execution logged for strategy {rec.strategy_id}; "
                    "no real financial or external carrier transaction performed."
                ),
            }
        else:
            rec.execution_outcome = {
                "executed": False,
                "simulated": True,
                "recorded_at_utc": now_iso,
                "message": "Action blocked because human operator rejected the recommendation.",
            }
        return rec

    def execute_if_approved(self, recommendation_id: str) -> dict[str, Any]:
        """Enforce human approval before any consequential action can proceed."""
        if recommendation_id not in self._records:
            raise KeyError(f"Unknown recommendation id '{recommendation_id}'.")
        rec = self._records[recommendation_id]
        if rec.status != "Approved":
            raise ApprovalGuardError(
                f"Cannot execute recommendation '{recommendation_id}' while status is '{rec.status}'."
            )
        return rec.execution_outcome or {"executed": True, "simulated": True}

    def get_record(self, recommendation_id: str) -> ApprovalRequestRecord:
        if recommendation_id not in self._records:
            raise KeyError(f"Unknown recommendation id '{recommendation_id}'.")
        return self._records[recommendation_id]

    def list_recommendations(self) -> list[dict[str, Any]]:
        """Return recommendations formatted for Member 4's UI (`recommendationService.js`)."""
        return [
            {
                "id": r.id,
                "workflowId": r.workflow_id,
                "eventId": r.event_id,
                "strategyId": r.strategy_id,
                "title": r.title,
                "reason": r.reason,
                "expectedBenefits": r.expected_benefits,
                "risksAndCaveats": r.risks_and_caveats,
                "status": r.status,
                "decisionNote": r.decision_note,
                "decidedBy": r.decided_by,
                "createdAt": r.created_at_utc,
                "decidedAt": r.decided_at_utc,
                "simulatedExecutionOnly": r.simulated_execution_only,
                "executionOutcome": r.execution_outcome,
            }
            for r in self._records.values()
        ]
