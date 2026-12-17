"""Database persistence & orchestration service for Agentic AI workflows."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agentic import (
    AgentExecutionRecord,
    AgentWorkflowRecord,
    ApprovalDecisionRecord,
    RecoveryRecommendationRecord,
    SupplyChainEventRecord,
)
from app.models.user import User

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agentic_ai.orchestrator.orchestrator import AgentOrchestrator  # noqa: E402
from agentic_ai.schemas.events import SupplyChainEvent  # noqa: E402

_orchestrator_singleton: AgentOrchestrator | None = None

AGENT_DISPLAY_META: dict[str, tuple[str, str]] = {
    "shipment_agent": ("Shipment Delay Predictor", "Logistics & Transit Risk"),
    "inventory_agent": ("InventoryGuard Sentinel", "Demand & Inventory Optimization"),
    "supplier_agent": ("SupplierRisk Watchdog", "Supplier Reliability & Sourcing"),
    "distribution_agent": ("RouteOptima Planner", "OR-Tools VRP Distribution"),
    "impact_analysis_agent": ("ImpactGraph Analyzer", "Downstream Dependency Graph"),
    "recovery_planning_agent": ("RecoveryMitigator AI", "Multi-Criteria Recovery Planner"),
}


def get_backend_orchestrator() -> AgentOrchestrator:
    global _orchestrator_singleton
    if _orchestrator_singleton is None:
        _orchestrator_singleton = AgentOrchestrator()
    return _orchestrator_singleton


def _serialize_workflow_from_db(
    db: Session, wf: AgentWorkflowRecord
) -> dict[str, Any]:
    executions = db.scalars(
        select(AgentExecutionRecord)
        .where(AgentExecutionRecord.workflow_id == wf.workflow_id)
        .order_by(AgentExecutionRecord.id)
    ).all()
    rec = db.scalar(
        select(RecoveryRecommendationRecord).where(
            RecoveryRecommendationRecord.workflow_id == wf.workflow_id
        )
    )
    decision = (
        db.scalar(
            select(ApprovalDecisionRecord).where(
                ApprovalDecisionRecord.recommendation_id == rec.id
            )
        )
        if rec
        else None
    )

    agent_responses = {
        ex.agent_name: {
            "agent_name": ex.agent_name,
            "status": ex.status,
            "event_id": wf.event_id,
            "risk_level": ex.risk_level,
            "findings": json.loads(ex.findings_json),
            "recommendations": json.loads(ex.recommendations_json),
            "evidence": json.loads(ex.evidence_json),
            "data_quality": json.loads(ex.data_quality_json),
            "execution_time_ms": ex.execution_time_ms,
            "error_message": ex.error_message,
        }
        for ex in executions
    }

    return {
        "workflow_id": wf.workflow_id,
        "event_id": wf.event_id,
        "event_type": wf.event_type,
        "is_simulated_event": wf.is_simulated_event,
        "status": wf.status,
        "dispatched_agents": json.loads(wf.dispatched_agents_json),
        "agent_responses": agent_responses,
        "conflicts_detected": json.loads(wf.conflicts_json),
        "impact_report": json.loads(wf.impact_report_json) if wf.impact_report_json else None,
        "recovery_plan": json.loads(wf.recovery_plan_json) if wf.recovery_plan_json else None,
        "approval_request": format_recommendation_for_ui(rec, decision) if rec else None,
        "audit_log": json.loads(wf.audit_log_json),
        "created_at": wf.created_at.isoformat(),
    }


def format_recommendation_for_ui(
    rec: RecoveryRecommendationRecord,
    decision: ApprovalDecisionRecord | None = None,
) -> dict[str, Any]:
    return {
        "id": rec.id,
        "workflowId": rec.workflow_id,
        "eventId": rec.event_id,
        "strategyId": rec.strategy_id,
        "title": rec.title,
        "sourceType": "Simulated AI Recommendation" if rec.simulated_execution_only else "Live AI",
        "problemDescription": rec.problem_description,
        "suggestedAction": rec.suggested_action,
        "expectedBenefit": rec.expected_benefit,
        "riskLevel": rec.risk_level,
        "priority": rec.priority,
        "confidence": rec.confidence,
        "status": rec.status,
        "tradeoffs": json.loads(rec.tradeoffs_json),
        "evidence": json.loads(rec.evidence_json),
        "decisionNote": decision.decision_note if decision else "",
        "decidedBy": decision.decided_by_username if decision else None,
        "decidedAt": decision.decided_at.strftime("%Y-%m-%d %H:%M") if decision else None,
        "createdAt": rec.created_at.strftime("%Y-%m-%d %H:%M"),
        "simulatedExecutionOnly": rec.simulated_execution_only,
        "executionOutcome": json.loads(decision.execution_outcome_json) if decision else None,
    }


def process_and_persist_event(
    db: Session,
    raw_event: dict[str, Any],
    user: User,
) -> dict[str, Any]:
    """Validate event, enforce DB idempotency, run AgentOrchestrator, and persist all records."""
    try:
        event = SupplyChainEvent(**raw_event)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if event.source == "synthetic_simulator":
        event.is_simulated = True

    idem_key = event.resolved_idempotency_key()
    existing_evt = db.scalar(
        select(SupplyChainEventRecord).where(
            (SupplyChainEventRecord.idempotency_key == idem_key)
            | (SupplyChainEventRecord.event_id == event.event_id)
        )
    )
    if existing_evt is not None:
        existing_wf = db.scalar(
            select(AgentWorkflowRecord).where(
                AgentWorkflowRecord.event_id == existing_evt.event_id
            )
        )
        if existing_wf is not None:
            out = _serialize_workflow_from_db(db, existing_wf)
            out["duplicate_event_ignored"] = True
            return out

    orch = get_backend_orchestrator()
    # Run orchestrator (isolated from DB transaction until verified)
    result = orch.handle_event(event)

    evt_row = SupplyChainEventRecord(
        event_id=result["event_id"],
        event_type=result["event_type"],
        source=event.source,
        is_simulated=event.is_simulated,
        severity_hint=event.severity_hint,
        idempotency_key=idem_key,
        payload_json=json.dumps(event.payload),
        disruption_status="Active",
        created_by=user.id,
    )
    db.add(evt_row)
    db.flush()

    wf_row = AgentWorkflowRecord(
        workflow_id=result["workflow_id"],
        event_id=result["event_id"],
        event_type=result["event_type"],
        is_simulated_event=bool(result.get("is_simulated_event", False)),
        status=result["status"],
        dispatched_agents_json=json.dumps(result["dispatched_agents"]),
        conflicts_json=json.dumps(result.get("conflicts_detected", [])),
        impact_report_json=json.dumps(result.get("impact_report")),
        recovery_plan_json=json.dumps(result.get("recovery_plan")),
        audit_log_json=json.dumps(result.get("audit_log", [])),
    )
    db.add(wf_row)
    db.flush()

    for agent_name, resp in result["agent_responses"].items():
        db.add(
            AgentExecutionRecord(
                workflow_id=result["workflow_id"],
                agent_name=agent_name,
                status=resp["status"],
                risk_level=resp["risk_level"],
                findings_json=json.dumps(resp.get("findings", [])),
                recommendations_json=json.dumps(resp.get("recommendations", [])),
                evidence_json=json.dumps(resp.get("evidence", [])),
                data_quality_json=json.dumps(resp.get("data_quality", {})),
                execution_time_ms=float(resp.get("execution_time_ms", 0.0)),
                error_message=resp.get("error_message"),
            )
        )

    plan = result.get("recovery_plan") or {}
    strategies = plan.get("strategies", [])
    top_strat = next(
        (s for s in strategies if s["strategy_id"] == plan.get("recommended_strategy_id")),
        strategies[0] if strategies else None,
    )
    impact = result.get("impact_report") or {}
    cascading = "; ".join(impact.get("cascading_risks", [])) or result["event_type"]
    app_req = result["approval_request"]

    risk_raw = "Medium"
    if top_strat and top_strat["criteria"]["stockout_risk_after_action"] >= 0.3:
        risk_raw = "High"
    elif impact.get("impact_scope_score", 0) >= 70:
        risk_raw = "High"

    rec_row = RecoveryRecommendationRecord(
        id=app_req["id"],
        workflow_id=result["workflow_id"],
        event_id=result["event_id"],
        strategy_id=app_req["strategy_id"],
        title=app_req["title"],
        problem_description=cascading,
        suggested_action=top_strat["description"] if top_strat else app_req["reason"],
        expected_benefit="; ".join(app_req.get("expected_benefits", [])),
        risk_level=risk_raw,
        priority="Critical" if impact.get("impact_scope_score", 0) >= 80 else "High",
        confidence=int(round(top_strat["overall_score"])) if top_strat else 75,
        status="Pending",
        tradeoffs_json=json.dumps(
            [s.get("tradeoff_explanation", "") for s in strategies[:3]]
        ),
        evidence_json=json.dumps(top_strat.get("supporting_evidence", []) if top_strat else []),
        simulated_execution_only=True,
    )
    db.add(rec_row)
    db.commit()

    result["persisted"] = True
    result["approval_request"] = format_recommendation_for_ui(rec_row)
    return result


def record_human_decision_in_db(
    db: Session,
    recommendation_id: str,
    decision: str,
    note: str,
    user: User,
) -> dict[str, Any]:
    """Persist human approval or rejection with strict Pending-only state guard."""
    rec = db.get(RecoveryRecommendationRecord, recommendation_id)
    if rec is None:
        raise HTTPException(404, f"Recommendation '{recommendation_id}' not found")
    if rec.status != "Pending":
        raise HTTPException(
            409, f"Recommendation '{recommendation_id}' already decided as '{rec.status}'"
        )

    norm = decision.strip().lower()
    if norm not in ("approve", "approved", "reject", "rejected"):
        raise HTTPException(422, "decision must be 'approve' or 'reject'")

    final_status = "Approved" if norm.startswith("approve") else "Rejected"
    now_iso = datetime.now(timezone.utc).isoformat()
    outcome = (
        {
            "executed": True,
            "simulated": True,
            "recorded_at_utc": now_iso,
            "message": f"Simulated execution logged for {rec.strategy_id}; no external transaction executed.",
        }
        if final_status == "Approved"
        else {
            "executed": False,
            "simulated": True,
            "recorded_at_utc": now_iso,
            "message": "Action blocked because operator rejected recommendation.",
        }
    )

    rec.status = final_status
    dec_row = ApprovalDecisionRecord(
        recommendation_id=rec.id,
        decision=final_status,
        decision_note=note or "",
        decided_by_user_id=user.id,
        decided_by_username=user.username,
        simulated_execution_only=True,
        execution_outcome_json=json.dumps(outcome),
    )
    db.add(dec_row)

    wf = db.scalar(
        select(AgentWorkflowRecord).where(AgentWorkflowRecord.workflow_id == rec.workflow_id)
    )
    if wf is not None:
        wf.status = "approved_and_logged" if final_status == "Approved" else "rejected"
        logs = json.loads(wf.audit_log_json)
        logs.append(f"[{now_iso}] Human decision '{final_status}' by '{user.username}'.")
        wf.audit_log_json = json.dumps(logs)

    db.commit()
    db.refresh(rec)
    db.refresh(dec_row)
    return format_recommendation_for_ui(rec, dec_row)
