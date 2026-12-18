"""Recovery Planning Agent: compares feasible strategies and ranks trade-offs."""

from __future__ import annotations

from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, DataQualityInfo
from agentic_ai.services.recovery_scoring import generate_and_rank_recovery_plan


class RecoveryPlanningAgent(BaseAgent):
    agent_name = "recovery_planning_agent"

    def _execute(self, task: AgentTask) -> AgentResponse:
        plan = generate_and_rank_recovery_plan(
            event_id=task.event_id,
            event_type=task.event_type,
            agent_outputs=task.context,
        )
        top = plan.strategies[0]
        findings = [
            f"Evaluated {len(plan.strategies)} feasible recovery strategies using deterministic weights.",
            plan.recommendation_rationale,
        ]
        recommendations = [
            f"[{s.strategy_id}] {s.title} (score={s.overall_score}/100, cost=${s.criteria.estimated_cost_usd})"
            for s in plan.strategies[:3]
        ]
        synthetic_used = any(
            bool(v.get("synthetic_data_used"))
            for v in task.context.values()
            if isinstance(v, dict)
        )

        rep_analysis = task.payload.get("replenishment_analysis")
        if isinstance(rep_analysis, dict):
            rec_qty = rep_analysis.get("recommended_qty", 0)
            lt = rep_analysis.get("estimated_lead_time_days", "N/A")
            backup_opts = rep_analysis.get("backup_distributor_options") or []
            findings.append(
                f"Replenishment vs Backup comparison: standard PO={rec_qty}u (LT {lt}d) vs "
                f"{len(backup_opts)} active backup distributor option(s)."
            )

        return AgentResponse(
            agent_name=self.agent_name,
            status="success",
            event_id=task.event_id,
            risk_level="high" if top.criteria.stockout_risk_after_action >= 0.3 else "medium",
            findings=findings,
            recommendations=recommendations,
            evidence=[plan.model_dump()],
            structured_data=plan.model_dump(),
            data_quality=DataQualityInfo(
                synthetic_data_used=synthetic_used,
                notes=["Human approval required before executing any recovery strategy."],
            ),
            requires_human_approval=True,
        )
