"""End-to-end integration test of the 11-step Shipment Delay workflow with real ML models."""

from __future__ import annotations

from agentic_ai.orchestrator.orchestrator import AgentOrchestrator


def test_e2e_shipment_delayed_workflow_with_real_ml_models() -> None:
    """Runs the full 11-step scenario against Member 2's trained models & OR-Tools."""
    orch = AgentOrchestrator()
    event = {
        "event_id": "EVT-E2E-001",
        "event_type": "shipment_delayed",
        "source": "synthetic_simulator",
        "payload": {
            "shipment_id": "SH-1042",
            "scheduled_shipping_days": 2,
            "shipping_mode": "Second Class",
            "order_item_quantity": 2,
            "product_price": 99.99,
            "sales": 199.98,
            "latitude": 18.25,
            "longitude": -66.03,
            "product_id": "FOODS_1_001",
            "store_id": "CA_1",
            "supplier_id": "4342d4b2ba6b161468c63a7e7cfce593",
            "dependent_order_ids": ["ORD-9001", "ORD-9002"],
            "n_customers": 10,
        },
    }

    result = orch.handle_event(event)

    assert result["is_simulated_event"] is True
    assert result["status"] == "awaiting_human_approval"
    assert result["dispatched_agents"] == [
        "shipment_agent",
        "inventory_agent",
        "supplier_agent",
        "distribution_agent",
        "impact_analysis_agent",
        "recovery_planning_agent",
    ]
    for name in result["dispatched_agents"]:
        assert result["agent_responses"][name]["status"] == "success"

    assert result["impact_report"]["impact_scope_score"] > 0
    assert len(result["recovery_plan"]["strategies"]) >= 4
    rec_id = result["approval_request"]["id"]

    # Step 10 & 11: Human approves and outcome is logged
    decision = orch.submit_human_decision(
        recommendation_id=rec_id,
        decision="approve",
        note="Approved simulated recovery strategy for demo",
        decided_by="ops_lead",
    )
    assert decision["status"] == "Approved"
    assert orch.get_workflow(result["workflow_id"])["status"] == "approved_and_logged"
