"""Deterministic multi-criteria recovery strategy generator and ranker."""

from __future__ import annotations

from typing import Any

from agentic_ai.schemas.recovery import RecoveryPlan, RecoveryStrategy, TradeoffCriteria

SCORING_WEIGHTS = {
    "delay_reduction": 0.30,
    "service_impact": 0.25,
    "stockout_mitigation": 0.25,
    "cost_efficiency": 0.10,
    "operational_feasibility": 0.10,
}


def _score_strategy(c: TradeoffCriteria) -> float:
    delay_norm = min(1.0, max(0.0, c.expected_delay_reduction_days / 4.0))
    service_norm = min(1.0, max(0.0, c.service_impact_score / 100.0))
    stockout_mit = 1.0 - min(1.0, max(0.0, c.stockout_risk_after_action))
    cost_eff = 1.0 / (1.0 + (c.estimated_cost_usd / 1000.0))
    feas = min(1.0, max(0.0, c.operational_feasibility))

    raw = 100.0 * (
        SCORING_WEIGHTS["delay_reduction"] * delay_norm
        + SCORING_WEIGHTS["service_impact"] * service_norm
        + SCORING_WEIGHTS["stockout_mitigation"] * stockout_mit
        + SCORING_WEIGHTS["cost_efficiency"] * cost_eff
        + SCORING_WEIGHTS["operational_feasibility"] * feas
    )
    return round(raw, 2)


def generate_and_rank_recovery_plan(
    event_id: str,
    event_type: str,
    agent_outputs: dict[str, dict[str, Any]],
) -> RecoveryPlan:
    """Generate feasible recovery strategies from verified agent outputs and rank them."""
    ship_data = agent_outputs.get("shipment_agent", {})
    inv_data = agent_outputs.get("inventory_agent", {})
    sup_data = agent_outputs.get("supplier_agent", {})
    dist_data = agent_outputs.get("distribution_agent", {})

    delay_days = max(0.5, float(ship_data.get("predicted_delay_days", 1.5)))
    stockout_risk = float(inv_data.get("stockout_risk_score", 0.25))
    reorder_qty = float(inv_data.get("recommended_order_quantity", 0.0))
    alternatives = sup_data.get("alternatives", [])
    dist_savings = dist_data.get("savings", {})
    dist_cost_saved = float(dist_savings.get("cost_saved", 0.0))

    strategies: list[RecoveryStrategy] = []

    # 1. Reallocate inventory / expedite buffer (only if inventory info exists)
    if inv_data.get("ok"):
        c1 = TradeoffCriteria(
            estimated_cost_usd=280.0,
            expected_delay_reduction_days=round(min(delay_days, 1.8), 2),
            service_impact_score=84.0,
            stockout_risk_after_action=round(max(0.02, stockout_risk * 0.45), 3),
            operational_feasibility=0.85,
        )
        strategies.append(
            RecoveryStrategy(
                strategy_id="STRAT-REALLOC",
                action_type="reallocate_inventory",
                title="Reallocate Safety Buffer & Expedite Stock Transfer",
                description=(
                    f"Reallocate safety stock for {inv_data.get('product_id', 'target SKU')} "
                    f"at {inv_data.get('store_id', 'affected hub')} to cover immediate demand."
                ),
                required_inputs_verified=True,
                preconditions_met=[
                    "Demand forecast and safety-stock thresholds evaluated.",
                    "Requires human confirmation of live warehouse transfer availability."
                    if inv_data.get("synthetic_data_used")
                    else "Live warehouse stock level verified.",
                ],
                criteria=c1,
                overall_score=_score_strategy(c1),
                tradeoff_explanation=(
                    "Fastest stockout protection with moderate inter-warehouse transfer cost; "
                    "does not fix upstream carrier delay."
                ),
                supporting_evidence=[
                    f"Forecast daily demand: {inv_data.get('forecast_daily_demand')} units",
                    f"Current stockout risk: {stockout_risk:.1%}",
                ],
            )
        )

    # 2. Alternative supplier reorder (only if supplier alternatives exist)
    if alternatives:
        best_alt = alternatives[0]
        c2 = TradeoffCriteria(
            estimated_cost_usd=650.0,
            expected_delay_reduction_days=round(min(delay_days, 2.2), 2),
            service_impact_score=88.0,
            stockout_risk_after_action=round(max(0.03, stockout_risk * 0.35), 3),
            operational_feasibility=0.72,
        )
        strategies.append(
            RecoveryStrategy(
                strategy_id="STRAT-ALTSUP",
                action_type="reorder_alternative_supplier",
                title="Source Emergency Replenishment from Higher-Reliability Seller",
                description=(
                    f"Place contingency replenishment ({max(reorder_qty, 50.0):.0f} units) "
                    f"with higher-scoring Olist seller {best_alt['supplier_id']} "
                    f"(score {best_alt['supplier_score']}/100)."
                ),
                required_inputs_verified=True,
                preconditions_met=[
                    f"Alternative seller on-time rate: {best_alt['on_time_delivery_rate']:.1%}",
                    "Contract/B2B onboarding check required before PO issuance.",
                ],
                criteria=c2,
                overall_score=_score_strategy(c2),
                tradeoff_explanation=(
                    "Reduces long-term stockout and repeat-delay risk, at higher procurement "
                    "cost and onboarding lead time."
                ),
                supporting_evidence=[
                    f"Candidate seller score: {best_alt['supplier_score']}/100",
                    f"EOQ reference quantity: {reorder_qty:.1f}",
                ],
            )
        )

    # 3. Alternative distribution route (only if OR-Tools produced a route plan)
    if dist_data.get("ok"):
        c3 = TradeoffCriteria(
            estimated_cost_usd=round(max(120.0, 400.0 - dist_cost_saved), 2),
            expected_delay_reduction_days=round(min(delay_days, 1.4), 2),
            service_impact_score=80.0,
            stockout_risk_after_action=round(max(0.05, stockout_risk * 0.75), 3),
            operational_feasibility=0.88,
        )
        strategies.append(
            RecoveryStrategy(
                strategy_id="STRAT-REROUTE",
                action_type="reroute_distribution",
                title="Re-optimise Distribution Routes via OR-Tools VRPTW",
                description=(
                    f"Switch to OR-Tools optimised dispatch sequence "
                    f"(saving {dist_savings.get('distance_reduction_pct', 0.0)}% route distance)."
                ),
                required_inputs_verified=True,
                preconditions_met=[
                    "OR-Tools VRPTW feasible route plan computed within fleet capacity."
                ],
                criteria=c3,
                overall_score=_score_strategy(c3),
                tradeoff_explanation=(
                    "Lowers transport cost and transit distance without procurement changes; "
                    "uses synthetic routing matrix until live carrier APIs are wired."
                ),
                supporting_evidence=[
                    f"Optimised distance reduction: {dist_savings.get('distance_reduction_pct', 0.0)}%",
                    f"Estimated route cost saved: ${dist_cost_saved:.2f}",
                ],
            )
        )

    # 4. Combined strategy when both inventory + routing/supplier signals are present
    if inv_data.get("ok") and (dist_data.get("ok") or alternatives):
        c4 = TradeoffCriteria(
            estimated_cost_usd=520.0,
            expected_delay_reduction_days=round(min(delay_days + 0.5, 3.0), 2),
            service_impact_score=93.0,
            stockout_risk_after_action=round(max(0.01, stockout_risk * 0.25), 3),
            operational_feasibility=0.78,
        )
        strategies.append(
            RecoveryStrategy(
                strategy_id="STRAT-COMBINED",
                action_type="combined_recovery",
                title="Combined Buffer Reallocation + Optimised Rerouting",
                description=(
                    "Protect immediate SKU availability via buffer reallocation while "
                    "re-optimising downstream delivery routes."
                ),
                required_inputs_verified=True,
                preconditions_met=[
                    "Inventory risk and OR-Tools routing/supplier alternatives both verified."
                ],
                criteria=c4,
                overall_score=_score_strategy(c4),
                tradeoff_explanation=(
                    "Highest service-level protection and delay mitigation, with moderate "
                    "coordination overhead across warehouse and dispatch teams."
                ),
                supporting_evidence=[
                    f"Predicted delay: {delay_days:.2f} days",
                    f"Stockout risk mitigated from {stockout_risk:.1%} to {c4.stockout_risk_after_action:.1%}",
                ],
            )
        )

    # 5. Always-available low-cost fallback: prioritise critical orders & adjust schedule
    c5 = TradeoffCriteria(
        estimated_cost_usd=75.0,
        expected_delay_reduction_days=0.5,
        service_impact_score=65.0,
        stockout_risk_after_action=round(stockout_risk, 3),
        operational_feasibility=0.96,
    )
    strategies.append(
        RecoveryStrategy(
            strategy_id="STRAT-PRIORITISE",
            action_type="prioritise_critical_orders",
            title="Prioritise Critical Orders & Adjust Fulfilment Schedule",
            description=(
                "Triage high-priority customer orders and communicate revised ETA windows "
                "without incurring emergency freight or procurement spend."
            ),
            required_inputs_verified=True,
            preconditions_met=["Requires only order queue prioritisation."],
            criteria=c5,
            overall_score=_score_strategy(c5),
            tradeoff_explanation=(
                "Lowest cost and highest feasibility, but does not reduce physical stockout risk."
            ),
            supporting_evidence=[f"Event type: {event_type}"],
        )
    )

    strategies.sort(key=lambda s: s.overall_score, reverse=True)
    top = strategies[0]
    rationale = (
        f"Selected '{top.title}' (score {top.overall_score}/100) because it delivers "
        f"the strongest balance of delay reduction ({top.criteria.expected_delay_reduction_days}d), "
        f"service preservation ({top.criteria.service_impact_score}/100), and stockout mitigation."
    )

    return RecoveryPlan(
        event_id=event_id,
        recommended_strategy_id=top.strategy_id,
        recommendation_rationale=rationale,
        strategies=strategies,
        scoring_weights=SCORING_WEIGHTS,
    )
