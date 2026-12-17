# Flagship End-to-End Workflow: Shipment Delay & Recovery

Verified in `backend/tests/test_fullstack_integration.py` (`test_fullstack_auth_rbac_ml_and_e2e_workflows`):

1. **Authentication:** Operator logs in via `POST /api/auth/login` (`OAuth2` bearer JWT).
2. **WebSocket Subscription:** Client connects to `/ws/events` with `{ "token": "..." }` and receives `{"event": "ready"}`.
3. **Event Ingestion (`POST /api/events`):**
   ```json
   {
     "event_type": "SHIPMENT_DELAYED",
     "shipment_id": "SHIP-DEMO-001",
     "event_source": "synthetic_demo",
     "is_simulated": true,
     "idempotency_key": "IDEM-FLAGSHIP-001",
     "payload": {
       "scheduled_shipping_days": 2,
       "shipping_mode": "Second Class",
       "product_id": "FOODS_1_001",
       "store_id": "CA_1",
       "supplier_id": "4342d4b2ba6b161468c63a7e7cfce593",
       "dependent_order_ids": ["ORD-9001"]
     }
   }
   ```
4. **Orchestration & ML Execution:**
   - `ShipmentAgent` calls `RandomForest` delay classifier/regressor (`DataCo`).
   - `InventoryAgent` calls `XGBoost` M5 demand forecast + EOQ/ROP/Safety Stock.
   - `SupplierAgent` scores Olist seller `4342d4b2ba6b161468c63a7e7cfce593` and identifies higher-scoring alternatives.
   - `DistributionAgent` runs Google OR-Tools VRPTW on synthetic routing inputs.
   - `ImpactAnalysisAgent` builds a `NetworkX` graph over verified IDs only.
   - `RecoveryPlanningAgent` ranks feasible strategies and creates a `Pending` `RecoveryRecommendationRecord`.
5. **Persistence & Real-Time Broadcast:** `SupplyChainEventRecord`, `AgentWorkflowRecord`, `AgentExecutionRecord`s, and `RecoveryRecommendationRecord` commit to DB; WebSocket broadcasts `workflow:updated` and `recommendation:created`.
6. **Human Approval (`POST /api/recommendations/{id}/decision`):** Admin approves (`{"decision": "approve"}`), creating an `ApprovalDecisionRecord`, updating workflow status to `approved_and_logged`, and logging simulated execution (subsequent re-decision returns `409 Conflict`).
