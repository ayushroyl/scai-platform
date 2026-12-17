"""Workflow state models for tracking multi-agent execution and audit logs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from agentic_ai.schemas.agent_responses import AgentResponse

WorkflowStatus = Literal[
    "created",
    "running",
    "awaiting_human_approval",
    "approved_and_logged",
    "rejected",
    "completed_no_action",
    "failed",
]


class WorkflowState(BaseModel):
    """Full execution state and audit trail for one supply-chain disruption workflow."""

    workflow_id: str
    event_id: str
    event_type: str
    is_simulated_event: bool = False
    status: WorkflowStatus = "created"
    created_at_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    updated_at_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    dispatched_agents: list[str] = Field(default_factory=list)
    agent_responses: dict[str, AgentResponse] = Field(default_factory=dict)
    conflicts_detected: list[str] = Field(default_factory=list)
    conflict_resolution_notes: list[str] = Field(default_factory=list)
    impact_report: dict[str, Any] | None = None
    recovery_plan: dict[str, Any] | None = None
    recommendation_id: str | None = None
    audit_log: list[str] = Field(default_factory=list)

    def add_log(self, message: str) -> None:
        ts = datetime.now(timezone.utc).isoformat()
        self.audit_log.append(f"[{ts}] {message}")
        self.updated_at_utc = ts
