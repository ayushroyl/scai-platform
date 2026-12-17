"""Standardized agent task inputs and structured agent response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

__all__ = [
    "AgentStatus",
    "RiskLevel",
    "DataQualityInfo",
    "AgentTask",
    "AgentResponse",
]

AgentStatus = Literal["success", "partial", "failed", "timeout", "skipped"]
RiskLevel = Literal["low", "medium", "high", "critical"]


class DataQualityInfo(BaseModel):
    """Explicit transparency metadata about synthetic data and missing fields."""

    synthetic_data_used: bool = False
    historical_data_used: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class AgentTask(BaseModel):
    """Structured task dispatched by the Orchestrator to a specialised agent."""

    event_id: str
    event_type: str
    target_agent: str
    payload: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=15.0, gt=0.0)


class AgentResponse(BaseModel):
    """Structured response returned by every specialised agent."""

    agent_name: str
    status: AgentStatus
    event_id: str
    risk_level: RiskLevel = "low"
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    structured_data: dict[str, Any] = Field(default_factory=dict)
    data_quality: DataQualityInfo = Field(default_factory=DataQualityInfo)
    requires_human_approval: bool = False
    execution_time_ms: float = 0.0
    error_message: str | None = None
