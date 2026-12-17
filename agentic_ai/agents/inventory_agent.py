"""Inventory Agent: forecasts demand and evaluates EOQ, ROP, Safety Stock, and stockout risk."""

from __future__ import annotations

from agentic_ai.adapters.inventory_adapter import InventoryAdapter, get_inventory_adapter
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, DataQualityInfo


class InventoryAgent(BaseAgent):
    agent_name = "inventory_agent"

    def __init__(self, inventory_adapter: InventoryAdapter | None = None) -> None:
        super().__init__()
        self._inventory = inventory_adapter or get_inventory_adapter()

    def _execute(self, task: AgentTask) -> AgentResponse:
        p = task.payload
        product_id = p.get("product_id")
        store_id = p.get("store_id") or p.get("warehouse_id")
        if not product_id or not store_id:
            return AgentResponse(
                agent_name=self.agent_name,
                status="partial",
                event_id=task.event_id,
                risk_level="low",
                findings=["Missing product_id or store_id; skipped M5 demand/inventory evaluation."],
                data_quality=DataQualityInfo(
                    missing_fields=[f for f in ("product_id", "store_id") if not p.get(f)]
                ),
            )

        horizon_days = int(p.get("horizon_days", 7))
        res = self._inventory.evaluate_inventory(
            product_id=str(product_id),
            store_id=str(store_id),
            current_stock=p.get("current_stock"),
            in_transit_qty=float(p.get("in_transit_qty", 0.0)),
            lead_time_days=float(p["lead_time_days"]) if p.get("lead_time_days") is not None else None,
            horizon_days=horizon_days,
        )

        risk_level = res["stockout_risk_level"]
        findings = [
            f"{product_id} @ {store_id}: forecast daily demand = {res['forecast_daily_demand']} units "
            f"({horizon_days}d total = {res['forecast_horizon_demand']}).",
            f"Net available stock = {res['net_available_stock']} vs Reorder Point = {res['reorder_point']} "
            f"(Safety Stock = {res['safety_stock']}).",
            f"Stockout risk: {res['stockout_risk_score']:.1%} ({risk_level.upper()}).",
        ]

        recommendations: list[str] = []
        if res["reorder_triggered"] or risk_level in ("medium", "high"):
            recommendations.append(
                f"Recommend replenishment of {res['recommended_order_quantity'] or res['eoq']} units (EOQ) "
                "or inter-warehouse safety buffer reallocation."
            )
        else:
            recommendations.append("Inventory coverage is adequate above reorder point.")

        return AgentResponse(
            agent_name=self.agent_name,
            status="success",
            event_id=task.event_id,
            risk_level=risk_level,
            findings=findings,
            recommendations=recommendations,
            evidence=[
                {
                    "source": "InventoryAdapter + M5 XGBoost",
                    "eoq": res["eoq"],
                    "safety_stock": res["safety_stock"],
                    "reorder_point": res["reorder_point"],
                    "stockout_risk_score": res["stockout_risk_score"],
                }
            ],
            structured_data=res,
            data_quality=DataQualityInfo(
                synthetic_data_used=res["synthetic_data_used"],
                historical_data_used=True,
                missing_fields=res["missing_fields"],
                notes=[res["stock_source_note"]],
            ),
            requires_human_approval=res["reorder_triggered"] or risk_level == "high",
        )
