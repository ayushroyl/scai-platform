"""Distribution Agent: evaluates OR-Tools VRP routing alternatives and savings."""

from __future__ import annotations

from agentic_ai.adapters.routing_adapter import RoutingAdapter, get_routing_adapter
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, DataQualityInfo


class DistributionAgent(BaseAgent):
    agent_name = "distribution_agent"

    def __init__(self, routing_adapter: RoutingAdapter | None = None) -> None:
        super().__init__()
        self._routing = routing_adapter or get_routing_adapter()

    def _execute(self, task: AgentTask) -> AgentResponse:
        p = task.payload
        res = self._routing.optimise_routes(
            scenario=p.get("routing_scenario"),
            n_customers=int(p.get("n_customers", 15)),
            enforce_time_windows=bool(p.get("enforce_time_windows", True)),
        )
        base = res["baseline"]
        opt = res["optimised"]
        sav = res["savings"]

        findings = [
            f"OR-Tools VRPTW reduced total route distance from {base['total_distance_km']} km "
            f"to {opt['total_distance_km']} km ({sav['distance_reduction_pct']}% reduction).",
            f"Estimated route cost reduced from ${base['total_route_cost']} to ${opt['total_route_cost']} "
            f"(${sav['cost_saved']} saved across {opt['vehicles_used']} vehicles).",
        ]
        recommendations = [
            f"Adopt OR-Tools optimised route plan across {opt['vehicles_used']} vehicles "
            "to recover transit slack."
        ]

        order_shortages = p.get("order_shortages") or p.get("unfulfilled_items") or []
        if order_shortages:
            total_shortage = sum(int(item.get("shortage_qty", 0)) for item in order_shortages if isinstance(item, dict))
            findings.append(
                f"Order shortage handover prepared for {len(order_shortages)} line item(s) "
                f"({total_shortage} units awaiting Phase 4 backup distributor sourcing)."
            )

        backup_discovery = p.get("backup_discovery")
        if isinstance(backup_discovery, dict):
            plan = backup_discovery.get("recommended_plan") or []
            total_fulfillable = backup_discovery.get("total_fulfillable_qty", 0)
            req_qty = backup_discovery.get("required_qty", 0)
            findings.append(
                f"Backup distributor discovery: {total_fulfillable}/{req_qty} units fulfillable "
                f"across {len(plan)} active partner distributor(s)."
            )
            if plan:
                top_names = ", ".join(
                    f"{c.get('distributor_name')} ({c.get('recommended_fulfill_qty')}u)"
                    for c in plan[:3]
                )
                recommendations.append(
                    f"Propose backup sourcing via ranked partners: {top_names} (subject to operator approval)."
                )

        structured_out = dict(res)
        if order_shortages:
            structured_out["order_shortage_handover"] = order_shortages
        if isinstance(backup_discovery, dict):
            structured_out["backup_sourcing"] = backup_discovery

        return AgentResponse(
            agent_name=self.agent_name,
            status="success",
            event_id=task.event_id,
            risk_level="medium" if task.event_type == "distribution_route_disruption" else "low",
            findings=findings,
            recommendations=recommendations,
            evidence=[
                {
                    "source": "Google OR-Tools VRPTW",
                    "baseline_km": base["total_distance_km"],
                    "optimised_km": opt["total_distance_km"],
                    "distance_reduction_pct": sav["distance_reduction_pct"],
                    "cost_saved": sav["cost_saved"],
                }
            ],
            structured_data=structured_out,
            data_quality=DataQualityInfo(
                synthetic_data_used=res["synthetic_data_used"],
                historical_data_used=False,
                notes=[res["note"]],
            ),
            requires_human_approval=True,
        )
