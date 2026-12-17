"""FastAPI router exposing Agentic AI endpoints for Member 1's Backend & Member 4's UI."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agentic_ai.orchestrator.orchestrator import AgentOrchestrator

router = APIRouter(prefix="/api", tags=["agentic-ai"])
_default_orchestrator: AgentOrchestrator | None = None


def get_orchestrator() -> AgentOrchestrator:
    global _default_orchestrator
    if _default_orchestrator is None:
        _default_orchestrator = AgentOrchestrator()
    return _default_orchestrator


class DecisionPayload(BaseModel):
    decision: str
    note: str = ""
    decided_by: str = "operations_manager"


@router.post("/events")
def ingest_and_process_event(event: dict[str, Any]) -> dict[str, Any]:
    try:
        return get_orchestrator().handle_event(event)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/workflows/{workflow_id}")
def get_workflow_status(workflow_id: str) -> dict[str, Any]:
    try:
        return get_orchestrator().get_workflow(workflow_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/agents")
def list_agents() -> dict[str, Any]:
    return get_orchestrator().list_agent_status()


@router.get("/recommendations")
def list_recommendations() -> list[dict[str, Any]]:
    return get_orchestrator().approval_service.list_recommendations()


@router.post("/recommendations/{recommendation_id}/decision")
def decide_recommendation(recommendation_id: str, body: DecisionPayload) -> dict[str, Any]:
    try:
        return get_orchestrator().submit_human_decision(
            recommendation_id=recommendation_id,
            decision=body.decision,
            note=body.note,
            decided_by=body.decided_by,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
