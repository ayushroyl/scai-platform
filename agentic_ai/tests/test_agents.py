"""Independent unit tests for all six specialised agents, timeouts, and error boundaries."""

from __future__ import annotations

import time

from agentic_ai.adapters.demand_adapter import DemandAdapter
from agentic_ai.adapters.inventory_adapter import InventoryAdapter
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.agents.distribution_agent import DistributionAgent
from agentic_ai.agents.impact_analysis_agent import ImpactAnalysisAgent
from agentic_ai.agents.inventory_agent import InventoryAgent
from agentic_ai.agents.recovery_planning_agent import RecoveryPlanningAgent
from agentic_ai.agents.shipment_agent import ShipmentAgent
from agentic_ai.agents.supplier_agent import SupplierAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask


class _SlowAgent(BaseAgent):
    agent_name = "slow_agent"

    def _execute(self, task: AgentTask) -> AgentResponse:
        time.sleep(0.5)
        return AgentResponse(agent_name=self.agent_name, status="success", event_id=task.event_id)


def test_agent_timeout_handling() -> None:
    resp = _SlowAgent().run(
        AgentTask(
            event_id="EVT-T1",
            event_type="shipment_delayed",
            target_agent="slow_agent",
            timeout_seconds=0.05,
        )
    )
    assert resp.status == "timeout"
    assert "Timeout" in (resp.error_message or "")


def test_shipment_agent_handles_missing_id_and_model_failure() -> None:
    class _BrokenShipAdapter:
        def predict_delay(self, payload: dict) -> dict:
            raise RuntimeError("Inference failed")

    # Missing shipment_id -> partial
    r1 = ShipmentAgent(shipment_adapter=_BrokenShipAdapter()).run(
        AgentTask(event_id="EVT-1", event_type="shipment_delayed", target_agent="shipment_agent", payload={})
    )
    assert r1.status == "partial"

    # Model failure -> failed (isolated, never crashes caller)
    r2 = ShipmentAgent(shipment_adapter=_BrokenShipAdapter()).run(
        AgentTask(
            event_id="EVT-2",
            event_type="shipment_delayed",
            target_agent="shipment_agent",
            payload={"shipment_id": "SH-1"},
        )
    )
    assert r2.status == "failed"


def test_inventory_agent_with_mocked_demand() -> None:
    class _MockDemandPred:
        def predict(self, product_id: str, store_id: str, horizon_days: int = 7) -> dict:
            return {
                "product_id": product_id,
                "store_id": store_id,
                "forecast_horizon_days": horizon_days,
                "predicted_demand": 70.0,
                "model_name": "XGBoost",
                "model_version": "1.0.0",
                "daily_forecasts": [{"predicted_demand": 10.0} for _ in range(7)],
            }

    inv_adapter = InventoryAdapter(demand_adapter=DemandAdapter(predictor=_MockDemandPred()))
    agent = InventoryAgent(inventory_adapter=inv_adapter)
    resp = agent.run(
        AgentTask(
            event_id="EVT-INV",
            event_type="inventory_below_reorder_point",
            target_agent="inventory_agent",
            payload={"product_id": "FOODS_1_001", "store_id": "CA_1", "current_stock": 10.0},
        )
    )
    assert resp.status == "success"
    assert resp.structured_data["reorder_triggered"] is True
    assert resp.data_quality.synthetic_data_used is False


def test_supplier_agent_missing_supplier_id_returns_partial() -> None:
    class _MockSupAdapter:
        def get_top_risk_suppliers(self, limit: int = 3, min_orders: int = 10) -> list:
            return [{"supplier_id": "S1", "supplier_score": 35.0}]

    resp = SupplierAgent(supplier_adapter=_MockSupAdapter()).run(
        AgentTask(event_id="EVT-S1", event_type="supplier_reliability_deteriorated", target_agent="supplier_agent", payload={})
    )
    assert resp.status == "partial"
    assert "supplier_id" in resp.data_quality.missing_fields


def test_distribution_impact_and_recovery_agents() -> None:
    dist_resp = DistributionAgent().run(
        AgentTask(
            event_id="EVT-D1",
            event_type="distribution_route_disruption",
            target_agent="distribution_agent",
            payload={"n_customers": 8},
        )
    )
    assert dist_resp.status == "success"
    assert dist_resp.data_quality.synthetic_data_used is True

    ctx = {
        "shipment_agent": {"delay_probability": 0.85, "predicted_delay_days": 2.0},
        "inventory_agent": {"ok": True, "stockout_risk_score": 0.65, "forecast_daily_demand": 10.0, "recommended_order_quantity": 120.0, "synthetic_data_used": True},
        "distribution_agent": dist_resp.structured_data,
    }
    imp_resp = ImpactAnalysisAgent().run(
        AgentTask(
            event_id="EVT-D1",
            event_type="shipment_delayed",
            target_agent="impact_analysis_agent",
            payload={"shipment_id": "SH-1", "product_id": "FOODS_1_001", "store_id": "CA_1"},
            context=ctx,
        )
    )
    assert imp_resp.status == "success"
    assert imp_resp.structured_data["impact_scope_score"] > 0

    rec_resp = RecoveryPlanningAgent().run(
        AgentTask(
            event_id="EVT-D1",
            event_type="shipment_delayed",
            target_agent="recovery_planning_agent",
            context=ctx,
        )
    )
    assert rec_resp.status == "success"
    assert rec_resp.requires_human_approval is True
    assert len(rec_resp.structured_data["strategies"]) >= 3
