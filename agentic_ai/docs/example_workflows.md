# Example Workflow: Shipment Delay Disruption (End-to-End)

## Input Event (`POST /api/events`)
```json
{
  "event_id": "EVT-DEMO-1042",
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
    "n_customers": 10
  }
}
```

## Human Decision Request (`POST /api/recommendations/{recommendation_id}/decision`)
```json
{
  "decision": "approve",
  "note": "Approved for demo",
  "decided_by": "ops_lead"
}
```

## Observed Orchestrator & Human Approval Output
```json
{
  "workflow_id": "WF-D1598755",
  "event_id": "EVT-DEMO-1042",
  "is_simulated_event": true,
  "dispatched_agents": [
    "shipment_agent",
    "inventory_agent",
    "supplier_agent",
    "distribution_agent",
    "impact_analysis_agent",
    "recovery_planning_agent"
  ],
  "conflicts_detected": [],
  "impact_scope_score": 100.0,
  "recommended_strategy_id": "STRAT-COMBINED",
  "recommendation_rationale": "Selected 'Combined Buffer Reallocation + Optimised Rerouting' (score 75.5/100) because it delivers the strongest balance of delay reduction (2.55d), service preservation (93.0/100), and stockout mitigation.",
  "approval_status": "Approved",
  "simulated_outcome": {
    "executed": true,
    "simulated": true,
    "recorded_at_utc": "2026-12-17T09:41:01.447656+00:00",
    "message": "Simulated execution logged for strategy STRAT-COMBINED; no real financial or external carrier transaction performed."
  }
}
```
