"""Schemas for impact analysis, recovery strategy comparison, and human approval."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ApprovalStatus = Literal["Pending", "Approved", "Rejected"]


class ImpactReport(BaseModel):
    """Downstream cascading impact report built from verified entity relationships."""

    event_id: str
    affected_shipments: list[str] = Field(default_factory=list)
    affected_orders: list[str] = Field(default_factory=list)
    affected_products: list[str] = Field(default_factory=list)
    affected_warehouses: list[str] = Field(default_factory=list)
    affected_suppliers: list[str] = Field(default_factory=list)
    cascading_risks: list[str] = Field(default_factory=list)
    dependency_edges: list[dict[str, str]] = Field(default_factory=list)
    impact_scope_score: float = Field(ge=0.0, le=100.0)
    data_limitations: list[str] = Field(default_factory=list)


class TradeoffCriteria(BaseModel):
    """Measurable criteria used to compare feasible recovery strategies."""

    estimated_cost_usd: float = Field(ge=0.0)
    expected_delay_reduction_days: float
    service_impact_score: float = Field(ge=0.0, le=100.0)
    stockout_risk_after_action: float = Field(ge=0.0, le=1.0)
    operational_feasibility: float = Field(ge=0.0, le=1.0)


class RecoveryStrategy(BaseModel):
    """One feasible recovery option evaluated and ranked by deterministic scoring."""

    strategy_id: str
    action_type: Literal[
        "reallocate_inventory",
        "reorder_alternative_supplier",
        "prioritise_critical_orders",
        "reroute_distribution",
        "adjust_fulfilment_schedule",
        "combined_recovery",
    ]
    title: str
    description: str
    required_inputs_verified: bool = True
    preconditions_met: list[str] = Field(default_factory=list)
    missing_constraints: list[str] = Field(default_factory=list)
    criteria: TradeoffCriteria
    overall_score: float = Field(ge=0.0, le=100.0)
    tradeoff_explanation: str
    supporting_evidence: list[str] = Field(default_factory=list)
    requires_human_approval: bool = True


class RecoveryPlan(BaseModel):
    """Ranked list of recovery strategies and the primary recommendation."""

    event_id: str
    recommended_strategy_id: str | None = None
    recommendation_rationale: str
    strategies: list[RecoveryStrategy] = Field(default_factory=list)
    scoring_weights: dict[str, float] = Field(default_factory=dict)


class ApprovalRequestRecord(BaseModel):
    """Human-in-the-loop approval record compatible with Member 4's UI."""

    id: str
    workflow_id: str
    event_id: str
    strategy_id: str
    title: str
    reason: str
    expected_benefits: list[str] = Field(default_factory=list)
    risks_and_caveats: list[str] = Field(default_factory=list)
    status: ApprovalStatus = "Pending"
    decision_note: str = ""
    decided_by: str | None = None
    created_at_utc: str
    decided_at_utc: str | None = None
    simulated_execution_only: bool = True
    execution_outcome: dict[str, Any] | None = None
