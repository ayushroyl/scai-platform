"""Comprehensive full-stack integration tests: Auth, RBAC, DB persistence, 6 ML modules, WebSockets & E2E workflows."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", "sqlite:///" + (Path(_tmp.name) / "integration_test.db").as_posix())
os.environ.setdefault("JWT_SECRET", "integration-test-jwt-secret-at-least-32-chars")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.security import hasher  # noqa: E402
from app.db.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AgentExecutionRecord,
    AgentWorkflowRecord,
    ApprovalDecisionRecord,
    RecoveryRecommendationRecord,
    SupplyChainEventRecord,
    User,
)


def _setup_users() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        for username, role in [("op_int", "operator"), ("view_int", "viewer"), ("adm_int", "admin")]:
            if not db.scalar(select(User).where(User.username == username)):
                db.add(User(username=username, role=role, password_hash=hasher.hash("TestPassword123!")))
        db.commit()


def _login(client: TestClient, username: str) -> dict[str, str]:
    r = client.post(
        "/api/auth/login",
        data={"username": username, "password": "TestPassword123!"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_fullstack_auth_rbac_ml_and_e2e_workflows() -> None:
    _setup_users()
    with TestClient(app) as client:
        # 1. Health & unauthenticated guard
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/agents").status_code == 401
        assert client.get("/api/recommendations").status_code == 401
        assert client.post("/api/events", json={}).status_code == 401

        op_headers = _login(client, "op_int")
        viewer_headers = _login(client, "view_int")
        admin_headers = _login(client, "adm_int")

        # 2. Viewer RBAC enforcement (read allowed, write/approval forbidden)
        assert client.get("/api/agents", headers=viewer_headers).status_code == 200
        assert client.post(
            "/api/events",
            json={"event_type": "SHIPMENT_DELAYED", "shipment_id": "SHIP-DEMO-001"},
            headers=viewer_headers,
        ).status_code == 403

        # 3. Inventory DB CRUD
        inv_create = client.post(
            "/api/inventory",
            json={
                "sku": "FOODS_1_001",
                "name": "M5 Sample Food SKU",
                "category": "FOODS",
                "warehouse": "CA_1",
                "stock": 40,
                "reorderPoint": 120,
                "leadTimeDays": 5,
            },
            headers=op_headers,
        )
        assert inv_create.status_code == 201, inv_create.text
        inv_id = inv_create.json()["id"]
        assert inv_create.json()["status"] == "Low Stock"
        inv_list = client.get("/api/inventory", headers=viewer_headers).json()
        assert any(i["sku"] == "FOODS_1_001" for i in inv_list)
        inv_upd = client.put(
            f"/api/inventory/{inv_id}",
            json={"stock": 200},
            headers=op_headers,
        )
        assert inv_upd.status_code == 200
        assert inv_upd.json()["status"] == "In Stock"

        # 4. Direct ML/OR endpoints (Demand, Shipment Delay, Suppliers, OR-Tools Routing, Anomaly)
        dem = client.post(
            "/api/analytics/demand-forecast",
            json={"product_id": "FOODS_1_001", "store_id": "CA_1", "horizon_days": 7},
            headers=op_headers,
        )
        assert dem.status_code == 200, dem.text
        assert dem.json()["model_name"] == "XGBoost"
        assert dem.json()["predicted_demand"] >= 0

        ship = client.post(
            "/api/analytics/shipment-delay",
            json={
                "shipment_id": "SHIP-DEMO-001",
                "scheduled_shipping_days": 2,
                "shipping_mode": "Second Class",
                "order_item_quantity": 2,
                "product_price": 99.99,
                "sales": 199.98,
                "latitude": 18.25,
                "longitude": -66.03,
            },
            headers=op_headers,
        )
        assert ship.status_code == 200, ship.text
        assert 0.0 <= ship.json()["delay_probability"] <= 1.0

        sups = client.get("/api/suppliers?limit=5", headers=viewer_headers)
        assert sups.status_code == 200, sups.text
        assert len(sups.json()) == 5
        assert sups.json()[0]["isHistoricalMarketplaceSeller"] is True

        route = client.post(
            "/api/analytics/route-optimisation",
            json={"n_customers": 10, "enforce_time_windows": True},
            headers=op_headers,
        )
        assert route.status_code == 200, route.text
        assert route.json()["synthetic_data_used"] is True
        assert route.json()["optimised"]["total_distance_km"] <= route.json()["baseline"]["total_distance_km"]

        anom = client.post(
            "/api/analytics/anomaly-check",
            json={
                "entity_id": "ORD-ANOM-1",
                "features": {
                    "Days for shipping (real)": 6.0,
                    "delay_days": 4.0,
                    "Order Item Quantity": 50.0,
                    "Sales": 9999.0,
                    "Order Item Discount Rate": 0.25,
                },
            },
            headers=op_headers,
        )
        assert anom.status_code == 200, anom.text
        assert anom.json()["ok"] is True

        # 5. Flagship E2E Shipment Delay Workflow + WebSocket notifications + DB persistence
        invalid_evt = client.post(
            "/api/events",
            json={"event_type": "UNKNOWN_TYPE"},
            headers=op_headers,
        )
        assert invalid_evt.status_code == 422

        token_raw = op_headers["Authorization"].split(" ", 1)[1]
        with client.websocket_connect("/ws/events") as ws:
            ws.send_json({"token": token_raw})
            assert ws.receive_json()["event"] == "ready"

            evt_resp = client.post(
                "/api/events",
                json={
                    "event_type": "SHIPMENT_DELAYED",
                    "shipment_id": "SHIP-DEMO-001",
                    "event_source": "synthetic_demo",
                    "is_simulated": True,
                    "idempotency_key": "IDEM-FLAGSHIP-001",
                    "payload": {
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
                        "dependent_order_ids": ["ORD-9001"],
                        "n_customers": 10,
                    },
                },
                headers=op_headers,
            )
            assert evt_resp.status_code == 200, evt_resp.text
            body = evt_resp.json()
            assert body["persisted"] is True
            assert body["is_simulated_event"] is True
            assert body["status"] == "awaiting_human_approval"
            wf_id = body["workflow_id"]
            rec_id = body["approval_request"]["id"]

            ws_msg_1 = ws.receive_json()
            ws_msg_2 = ws.receive_json()
            assert {ws_msg_1["event"], ws_msg_2["event"]} == {
                "workflow:updated",
                "recommendation:created",
            }

        # Duplicate event idempotency -> returns existing workflow without duplicating DB rows
        dup_resp = client.post(
            "/api/events",
            json={
                "event_type": "SHIPMENT_DELAYED",
                "shipment_id": "SHIP-DEMO-001",
                "event_source": "synthetic_demo",
                "idempotency_key": "IDEM-FLAGSHIP-001",
            },
            headers=op_headers,
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json()["duplicate_event_ignored"] is True
        assert dup_resp.json()["workflow_id"] == wf_id

        # Workflow, agent monitoring, disruptions, and recommendations endpoints reflect DB state
        assert client.get(f"/api/workflows/{wf_id}", headers=viewer_headers).status_code == 200
        agents_data = client.get("/api/agents", headers=viewer_headers).json()
        assert len(agents_data["agents"]) == 6
        assert len(agents_data["logs"]) >= 6

        dis_list = client.get("/api/disruptions", headers=viewer_headers).json()
        assert len(dis_list) >= 1

        # Viewer cannot approve
        assert client.post(
            f"/api/recommendations/{rec_id}/decision",
            json={"decision": "approve"},
            headers=viewer_headers,
        ).status_code == 403

        # Admin approves -> persisted, and second decision blocked (409)
        dec = client.post(
            f"/api/recommendations/{rec_id}/decision",
            json={"decision": "approve", "note": "Approved in integration test"},
            headers=admin_headers,
        )
        assert dec.status_code == 200, dec.text
        assert dec.json()["status"] == "Approved"
        assert dec.json()["executionOutcome"]["simulated"] is True

        re_dec = client.post(
            f"/api/recommendations/{rec_id}/decision",
            json={"decision": "reject", "note": "Conflict check"},
            headers=admin_headers,
        )
        assert re_dec.status_code == 409

        # 6. Inventory shortage + human rejection workflow
        low_evt = client.post(
            "/api/events",
            json={
                "event_type": "INVENTORY_LOW",
                "product_id": "FOODS_1_001",
                "store_id": "CA_1",
                "current_stock": 1.0,
                "is_simulated": True,
            },
            headers=op_headers,
        )
        assert low_evt.status_code == 200, low_evt.text
        low_rec_id = low_evt.json()["approval_request"]["id"]
        rej = client.post(
            f"/api/recommendations/{low_rec_id}/decision",
            json={"decision": "reject", "note": "Manual stock count verified"},
            headers=op_headers,
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "Rejected"
        assert rej.json()["executionOutcome"]["executed"] is False

        # Verify DB counts directly
        with SessionLocal() as db:
            assert len(db.scalars(select(SupplyChainEventRecord)).all()) == 2
            assert len(db.scalars(select(AgentWorkflowRecord)).all()) == 2
            assert len(db.scalars(select(AgentExecutionRecord)).all()) >= 10
            assert len(db.scalars(select(RecoveryRecommendationRecord)).all()) == 2
            assert len(db.scalars(select(ApprovalDecisionRecord)).all()) == 2

    engine.dispose()
