"""Impact Analysis Agent: builds dependency graph and quantifies cascading disruption scope."""

from __future__ import annotations

from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, DataQualityInfo
from agentic_ai.services.impact_analysis import analyze_disruption_impact


class ImpactAnalysisAgent(BaseAgent):
    agent_name = "impact_analysis_agent"

    def _execute(self, task: AgentTask) -> AgentResponse:
        report = analyze_disruption_impact(
            event_id=task.event_id,
            event_type=task.event_type,
            payload=task.payload,
            agent_context=task.context,
        )
        score = report.impact_scope_score
        risk = "high" if score >= 65.0 else ("medium" if score >= 35.0 else "low")

        findings = [
            f"Impact scope score: {score}/100 across "
            f"{len(report.affected_shipments)} shipment(s), {len(report.affected_orders)} order(s), "
            f"{len(report.affected_products)} product(s), {len(report.affected_warehouses)} warehouse(s), "
            f"and {len(report.affected_suppliers)} supplier(s).",
            *report.cascading_risks,
        ]
        shortage_qty = task.payload.get("order_shortage_qty")
        if isinstance(shortage_qty, (int, float)) and shortage_qty > 0:
            findings.append(
                f"Unfulfilled order demand detected: {int(shortage_qty)} units require downstream replenishment or backup sourcing."
            )

        return AgentResponse(
            agent_name=self.agent_name,
            status="success",
            event_id=task.event_id,
            risk_level=risk,
            findings=findings,
            recommendations=[
                "Use verified impact scope to prioritise recovery actions for affected orders and SKUs."
            ],
            evidence=[report.model_dump()],
            structured_data=report.model_dump(),
            data_quality=DataQualityInfo(
                synthetic_data_used=False,
                historical_data_used=False,
                notes=report.data_limitations,
            ),
            requires_human_approval=False,
        )
