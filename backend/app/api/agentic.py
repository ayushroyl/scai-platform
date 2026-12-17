"""Authenticated FastAPI endpoints for Agentic AI orchestration & human approvals."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import current_user, writer
from app.db.database import get_db
from app.models.agentic import (
    AgentExecutionRecord,
    AgentWorkflowRecord,
    ApprovalDecisionRecord,
    RecoveryRecommendationRecord,
)
from app.models.user import User
from app.services.agentic_persistence import (
    AGENT_DISPLAY_META,
    _serialize_workflow_from_db,
    format_recommendation_for_ui,
    get_backend_orchestrator,
    process_and_persist_event,
    record_human_decision_in_db,
)
from app.services.websocket import publish

router = APIRouter(prefix="/api", tags=["Agentic AI"])


class DecisionBody(BaseModel):
    decision: str
    note: str = ""


@router.post("/events")
def submit_supply_chain_event(
    payload: dict[str, Any],
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    """Ingest a supply-chain event, run the 6-agent workflow, and persist results."""
    result = process_and_persist_event(db=db, raw_event=payload, user=user)
    tasks.add_task(publish, "workflow:updated", result["workflow_id"])
    if result.get("approval_request"):
        tasks.add_task(publish, "recommendation:created", result["approval_request"]["id"])
    return result


@router.get("/workflows")
def list_workflows(
    limit: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(AgentWorkflowRecord)
        .order_by(AgentWorkflowRecord.id.desc())
        .limit(min(limit, 100))
    ).all()
    return [_serialize_workflow_from_db(db, wf) for wf in rows]


@router.get("/workflows/{workflow_id}")
def get_workflow_detail(
    workflow_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    wf = db.scalar(
        select(AgentWorkflowRecord).where(AgentWorkflowRecord.workflow_id == workflow_id)
    )
    if wf is None:
        raise HTTPException(404, f"Workflow '{workflow_id}' not found")
    return _serialize_workflow_from_db(db, wf)


@router.get("/agents")
def list_agents_and_logs(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Return agent roster, latest DB execution stats, and execution logs for UI."""
    orch = get_backend_orchestrator()
    exec_rows = db.scalars(
        select(AgentExecutionRecord).order_by(AgentExecutionRecord.id.desc()).limit(50)
    ).all()

    latest_by_agent: dict[str, AgentExecutionRecord] = {}
    for row in exec_rows:
        if row.agent_name not in latest_by_agent:
            latest_by_agent[row.agent_name] = row

    agents_out: list[dict[str, Any]] = []
    for agent_id in orch.agents.keys():
        disp_name, disp_type = AGENT_DISPLAY_META.get(
            agent_id, (agent_id.replace("_", " ").title(), "Supply Chain Agent")
        )
        latest = latest_by_agent.get(agent_id)
        status_ui = "Idle"
        if latest:
            status_ui = "Failed" if latest.status in ("failed", "timeout") else "Active"
        agents_out.append(
            {
                "id": agent_id,
                "name": disp_name,
                "type": disp_type,
                "status": status_ui,
                "taskAssigned": (
                    json.loads(latest.findings_json)[0]
                    if latest and json.loads(latest.findings_json)
                    else f"Ready for {disp_type.lower()} orchestration"
                ),
                "lastExecution": (
                    latest.executed_at.strftime("%Y-%m-%d %H:%M:%S") if latest else "Never"
                ),
                "performance": 95.0 if (not latest or latest.status == "success") else 70.0,
                "lastResult": (
                    "Success"
                    if not latest or latest.status == "success"
                    else latest.status.title()
                ),
                "latencyMs": round(latest.execution_time_ms, 1) if latest else 0.0,
            }
        )

    logs_out: list[dict[str, Any]] = []
    for row in exec_rows[:20]:
        disp_name, _ = AGENT_DISPLAY_META.get(row.agent_name, (row.agent_name, ""))
        findings = json.loads(row.findings_json)
        logs_out.append(
            {
                "id": f"LOG-{row.id}",
                "timestamp": row.executed_at.strftime("%H:%M:%S"),
                "agent": disp_name,
                "level": (
                    "ERROR"
                    if row.status in ("failed", "timeout")
                    else ("WARNING" if row.risk_level in ("high", "critical") else "SUCCESS")
                ),
                "message": findings[0] if findings else f"Executed with status={row.status}",
            }
        )

    return {"agents": agents_out, "logs": logs_out}


@router.post("/agents/{agent_id}/execute")
def execute_agent_check(
    agent_id: str,
    payload: dict[str, Any] | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    """Run an on-demand diagnostic check against a specific registered agent."""
    orch = get_backend_orchestrator()
    if agent_id not in orch.agents:
        raise HTTPException(404, f"Unknown agent '{agent_id}'")

    from agentic_ai.schemas.agent_responses import AgentTask

    task = AgentTask(
        event_id="EVT-DIAGNOSTIC",
        event_type="shipment_delayed",
        target_agent=agent_id,
        payload=payload or {},
        context={},
        timeout_seconds=10.0,
    )
    resp = orch.dispatcher.dispatch(agent_id, task)
    return {
        "executed": True,
        "simulated": False,
        "agent_response": resp.model_dump(),
    }


@router.get("/recommendations")
def list_recommendations(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(RecoveryRecommendationRecord).order_by(
            RecoveryRecommendationRecord.created_at.desc()
        )
    ).all()
    decisions = {
        d.recommendation_id: d
        for d in db.scalars(select(ApprovalDecisionRecord)).all()
    }
    return [format_recommendation_for_ui(r, decisions.get(r.id)) for r in rows]


@router.post("/recommendations/{recommendation_id}/decision")
def decide_recommendation(
    recommendation_id: str,
    body: DecisionBody,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    """Approve or reject a pending recommendation (requires operator or admin role)."""
    updated = record_human_decision_in_db(
        db=db,
        recommendation_id=recommendation_id,
        decision=body.decision,
        note=body.note,
        user=user,
    )
    tasks.add_task(publish, "recommendation:decided", recommendation_id)
    return updated
