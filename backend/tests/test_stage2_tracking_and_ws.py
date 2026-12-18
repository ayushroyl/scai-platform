"""Stage 2 Tests: Ownership-scoped WebSocket security and GPS tracking validation."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.core import security
from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import (
    CustomerOrder,
    PartnerDistributor,
    Shipment,
    ShipmentLocationHistory,
    User,
    Warehouse,
)
from app.services import websocket as ws_service


@pytest.fixture()
def stage2_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "stage2_ws_gps.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    def _override_get_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db
    monkeypatch.setattr(security, "SessionLocal", SessionLocal)
    monkeypatch.setattr(ws_service, "SessionLocal", SessionLocal)

    pw_hash = hasher.hash("TestPass123!")
    with SessionLocal() as db:
        wh1 = Warehouse(code="WH-S2-BLR", name="Bengaluru Hub", location="Bengaluru")
        wh2 = Warehouse(code="WH-S2-MYS", name="Mysuru Hub", location="Mysuru")
        db.add_all([wh1, wh2])
        db.flush()

        admin = User(username="s2_admin", password_hash=pw_hash, role="admin")
        op = User(
            username="s2_op",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=wh1.id,
        )
        drv1 = User(username="s2_drv1", password_hash=pw_hash, role="driver")
        drv2 = User(username="s2_drv2", password_hash=pw_hash, role="driver")
        cust1 = User(username="s2_cust1", password_hash=pw_hash, role="customer")
        cust2 = User(username="s2_cust2", password_hash=pw_hash, role="customer")
        dist_u1 = User(username="s2_dist1", password_hash=pw_hash, role="distributor")
        viewer = User(
            username="s2_viewer",
            password_hash=pw_hash,
            role="viewer",
            assigned_warehouse_id=wh1.id,
        )
        op_unassigned = User(
            username="s2_op_unassigned",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=None,
        )
        viewer_unassigned = User(
            username="s2_viewer_unassigned",
            password_hash=pw_hash,
            role="viewer",
            assigned_warehouse_id=None,
        )
        db.add_all(
            [
                admin,
                op,
                drv1,
                drv2,
                cust1,
                cust2,
                dist_u1,
                viewer,
                op_unassigned,
                viewer_unassigned,
            ]
        )
        db.flush()

        dist1 = PartnerDistributor(
            distributor_code="DIST-S2-1",
            name="Coastal Partner",
            location="Mangaluru",
            owner_user_id=dist_u1.id,
            partnership_status="ACTIVE",
        )
        db.add(dist1)
        db.flush()

        ord1 = CustomerOrder(
            order_number="ORD-S2-1",
            customer_user_id=cust1.id,
            customer_ref="s2_cust1",
            warehouse_id=wh1.id,
            status="CONFIRMED",
        )
        ord2 = CustomerOrder(
            order_number="ORD-S2-2",
            customer_user_id=cust2.id,
            customer_ref="s2_cust2",
            warehouse_id=wh2.id,
            status="CONFIRMED",
        )
        db.add_all([ord1, ord2])
        db.flush()

        s1 = Shipment(
            tracking_id="SCAI-S2-1",
            product_name="Cargo One",
            quantity=50,
            origin="Bengaluru",
            destination="Mangaluru",
            current_location="Bengaluru",
            status="IN_TRANSIT",
            origin_warehouse_id=wh1.id,
            assigned_driver_id=drv1.id,
            order_id=ord1.id,
        )
        s2 = Shipment(
            tracking_id="SCAI-S2-2",
            product_name="Cargo Two",
            quantity=30,
            origin="Mysuru",
            destination="Udupi",
            current_location="Mysuru",
            status="IN_TRANSIT",
            origin_warehouse_id=wh2.id,
            assigned_driver_id=drv2.id,
            order_id=ord2.id,
            partner_distributor_id=dist1.id,
        )
        s3 = Shipment(
            tracking_id="SCAI-S2-3",
            product_name="Cargo Three",
            quantity=10,
            origin="Bengaluru",
            destination="Hassan",
            current_location="Bengaluru",
            status="IN_TRANSIT",
            origin_warehouse_id=wh1.id,
            assigned_driver_id=drv1.id,
        )
        db.add_all([s1, s2, s3])
        db.commit()

    client = TestClient(app)
    try:
        yield (
            client,
            SessionLocal,
            {
                "admin": admin,
                "op": op,
                "drv1": drv1,
                "drv2": drv2,
                "cust1": cust1,
                "cust2": cust2,
                "dist1": dist_u1,
                "viewer": viewer,
                "op_unassigned": op_unassigned,
                "viewer_unassigned": viewer_unassigned,
                "wh1_id": wh1.id,
                "wh2_id": wh2.id,
            },
        )
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _hdr(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user)}"}


def test_websocket_auth_and_ownership_scoping(stage2_env):
    client, SessionLocal, users = stage2_env

    # Unauthenticated / bad token rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/events") as ws:
            ws.send_json({"token": "invalid.jwt.token"})
            ws.receive_json()

    with client.websocket_connect("/ws/events") as ws_admin, client.websocket_connect(
        "/ws/events"
    ) as ws_drv1, client.websocket_connect("/ws/events") as ws_drv2, client.websocket_connect(
        "/ws/events"
    ) as ws_cust1, client.websocket_connect("/ws/events") as ws_cust2, client.websocket_connect(
        "/ws/events"
    ) as ws_dist1, client.websocket_connect(
        "/ws/events"
    ) as ws_op, client.websocket_connect(
        "/ws/events"
    ) as ws_viewer:
        for sock, u in (
            (ws_admin, users["admin"]),
            (ws_drv1, users["drv1"]),
            (ws_drv2, users["drv2"]),
            (ws_cust1, users["cust1"]),
            (ws_cust2, users["cust2"]),
            (ws_dist1, users["dist1"]),
            (ws_op, users["op"]),
            (ws_viewer, users["viewer"]),
        ):
            sock.send_json({"token": issue_token(u)})
            ready = sock.receive_json()
            assert ready["event"] == "ready"
            assert ready["role"] == u.role

        # Driver 1 cannot subscribe to Driver 2's shipment
        ws_drv1.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_drv1.receive_json()["event"] == "subscription_denied"

        # Customer 1 cannot subscribe to Customer 2's shipment
        ws_cust1.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_cust1.receive_json()["event"] == "subscription_denied"

        # Distributor 1 cannot subscribe to unrelated SCAI-S2-1, CAN subscribe to SCAI-S2-2
        ws_dist1.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-1"})
        assert ws_dist1.receive_json()["event"] == "subscription_denied"
        ws_dist1.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_dist1.receive_json()["event"] == "subscribed"

        # Operator & Viewer scoped to wh1 CANNOT subscribe to wh2 shipment (SCAI-S2-2), CAN subscribe to SCAI-S2-1
        ws_op.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_op.receive_json()["event"] == "subscription_denied"
        ws_op.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-1"})
        assert ws_op.receive_json()["event"] == "subscribed"

        ws_viewer.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_viewer.receive_json()["event"] == "subscription_denied"
        ws_viewer.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-1"})
        assert ws_viewer.receive_json()["event"] == "subscribed"

        # Admin can subscribe to both wh1 and wh2 shipments
        ws_admin.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-1"})
        assert ws_admin.receive_json()["event"] == "subscribed"
        ws_admin.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_admin.receive_json()["event"] == "subscribed"

        # Missing / non-existent shipment denied
        ws_op.send_json({"action": "subscribe", "tracking_id": "SCAI-MISSING"})
        assert ws_op.receive_json()["event"] == "subscription_denied"

        # Publish event for SCAI-S2-1: ONLY admin, drv1, cust1, wh1 op, wh1 viewer receive it
        asyncio.run(ws_service.publish("shipment:gps", "SCAI-S2-1"))

        assert ws_admin.receive_json() == {"event": "shipment:gps", "tracking_id": "SCAI-S2-1"}
        assert ws_drv1.receive_json() == {"event": "shipment:gps", "tracking_id": "SCAI-S2-1"}
        assert ws_cust1.receive_json() == {"event": "shipment:gps", "tracking_id": "SCAI-S2-1"}
        assert ws_op.receive_json() == {"event": "shipment:gps", "tracking_id": "SCAI-S2-1"}
        assert ws_viewer.receive_json() == {"event": "shipment:gps", "tracking_id": "SCAI-S2-1"}

        for unauth_sock in (ws_drv2, ws_cust2, ws_dist1):
            unauth_sock.send_json({"action": "ping"})
            assert unauth_sock.receive_json()["event"] == "pong"

        # Publish event for wh2 shipment (SCAI-S2-2): wh1 operator & viewer receive ZERO events
        asyncio.run(ws_service.publish("shipment:updated", "SCAI-S2-2"))
        assert ws_admin.receive_json() == {"event": "shipment:updated", "tracking_id": "SCAI-S2-2"}
        assert ws_dist1.receive_json() == {"event": "shipment:updated", "tracking_id": "SCAI-S2-2"}
        for out_of_scope in (ws_op, ws_viewer, ws_drv1, ws_cust1):
            out_of_scope.send_json({"action": "ping"})
            assert out_of_scope.receive_json()["event"] == "pong"

        # Deleted / missing shipment publishes no events even if previously subscribed
        with SessionLocal() as db:
            dead = db.scalar(select(Shipment).where(Shipment.tracking_id == "SCAI-S2-1"))
            assert dead is not None
            db.delete(dead)
            db.commit()
        asyncio.run(ws_service.publish("shipment:gps", "SCAI-S2-1"))
        ws_admin.send_json({"action": "ping"})
        assert ws_admin.receive_json()["event"] == "pong"
        ws_op.send_json({"action": "ping"})
        assert ws_op.receive_json()["event"] == "pong"

    # Reconnect as scoped operator still cannot subscribe to wh2 shipment
    with client.websocket_connect("/ws/events") as ws_op_re:
        ws_op_re.send_json({"token": issue_token(users["op"])})
        assert ws_op_re.receive_json()["event"] == "ready"
        ws_op_re.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_op_re.receive_json()["event"] == "subscription_denied"


def test_gps_authorization_validation_and_deduplication(stage2_env):
    client, SessionLocal, users = stage2_env
    drv1_h = _hdr(users["drv1"])
    drv2_h = _hdr(users["drv2"])
    cust1_h = _hdr(users["cust1"])
    dist1_h = _hdr(users["dist1"])
    op_h = _hdr(users["op"])
    viewer_h = _hdr(users["viewer"])

    # Unassigned driver, customer, distributor, and viewer cannot start, stop, or push GPS
    for bad_h in (drv2_h, cust1_h, dist1_h, viewer_h):
        assert client.post("/api/shipments/SCAI-S2-1/gps/start", headers=bad_h).status_code == 403
        assert client.post("/api/shipments/SCAI-S2-1/gps/stop", headers=bad_h).status_code == 403
        assert (
            client.post(
                "/api/shipments/SCAI-S2-1/gps",
                headers=bad_h,
                json={"latitude": 12.97, "longitude": 77.59},
            ).status_code
            == 403
        )

    # Assigned driver starts GPS
    assert client.post("/api/shipments/SCAI-S2-1/gps/start", headers=drv1_h).status_code == 200

    # Invalid coordinates rejected (422)
    assert (
        client.post(
            "/api/shipments/SCAI-S2-1/gps",
            headers=drv1_h,
            json={"latitude": 95.0, "longitude": 77.59},
        ).status_code
        == 422
    )

    # Stale reading (>15 min) rejected (400)
    stale_ts = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    assert (
        client.post(
            "/api/shipments/SCAI-S2-1/gps",
            headers=drv1_h,
            json={"latitude": 12.97, "longitude": 77.59, "recorded_at": stale_ts},
        ).status_code
        == 400
    )

    # Valid GPS push + duplicate identical reading within 10s suppressed
    now_iso = datetime.now(timezone.utc).isoformat()
    r1 = client.post(
        "/api/shipments/SCAI-S2-1/gps",
        headers=drv1_h,
        json={"latitude": 12.9716, "longitude": 77.5946, "recorded_at": now_iso},
    )
    assert r1.status_code == 201
    r2 = client.post(
        "/api/shipments/SCAI-S2-1/gps",
        headers=drv1_h,
        json={"latitude": 12.9716, "longitude": 77.5946, "recorded_at": now_iso},
    )
    assert r2.status_code == 201
    assert r2.json()["id"] == r1.json()["id"]

    with SessionLocal() as db:
        rows = db.scalars(select(ShipmentLocationHistory)).all()
        assert len(rows) == 1

    # Complete shipment -> GPS tracking automatically stops and rejects new updates
    assert (
        client.patch(
            "/api/shipments/SCAI-S2-1/status",
            headers=op_h,
            json={"status": "ARRIVED", "location": "Mangaluru"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/shipments/SCAI-S2-1/status",
            headers=op_h,
            json={"status": "DELIVERED", "location": "Mangaluru"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/shipments/SCAI-S2-1/gps",
            headers=drv1_h,
            json={"latitude": 12.9141, "longitude": 74.8560},
        ).status_code
        == 409
    )

    # Cancelled shipment also rejects GPS start and updates
    assert client.post("/api/shipments/SCAI-S2-3/gps/start", headers=drv1_h).status_code == 200
    assert (
        client.patch(
            "/api/shipments/SCAI-S2-3/status",
            headers=op_h,
            json={"status": "CANCELLED", "location": "Bengaluru"},
        ).status_code
        == 200
    )
    assert client.post("/api/shipments/SCAI-S2-3/gps/start", headers=drv1_h).status_code == 409
    assert (
        client.post(
            "/api/shipments/SCAI-S2-3/gps",
            headers=drv1_h,
            json={"latitude": 12.97, "longitude": 77.59},
        ).status_code
        == 409
    )


def test_fail_closed_warehouse_authorization_and_assignment(stage2_env):
    client, _, ctx = stage2_env
    admin_h = _hdr(ctx["admin"])
    op_wh1_h = _hdr(ctx["op"])
    viewer_wh1_h = _hdr(ctx["viewer"])
    op_null_h = _hdr(ctx["op_unassigned"])
    viewer_null_h = _hdr(ctx["viewer_unassigned"])

    # 1 & 4. Unassigned operator & viewer receive NO shipment list and 403 on shipment details
    assert client.get("/api/shipments", headers=op_null_h).json() == []
    assert client.get("/api/shipments", headers=viewer_null_h).json() == []
    assert client.get("/api/shipments/SCAI-S2-1", headers=op_null_h).status_code == 403
    assert client.get("/api/shipments/SCAI-S2-1", headers=viewer_null_h).status_code == 403

    # 6 & 7 & 8. Assigned operator & viewer see only wh1 shipments, blocked from wh2
    op_list = [s["tracking_id"] for s in client.get("/api/shipments", headers=op_wh1_h).json()]
    assert set(op_list) == {"SCAI-S2-1", "SCAI-S2-3"}
    v_list = [s["tracking_id"] for s in client.get("/api/shipments", headers=viewer_wh1_h).json()]
    assert set(v_list) == {"SCAI-S2-1", "SCAI-S2-3"}
    assert client.get("/api/shipments/SCAI-S2-2", headers=op_wh1_h).status_code == 403
    assert client.get("/api/shipments/SCAI-S2-2", headers=viewer_wh1_h).status_code == 403

    # 9. Admin retains cross-warehouse access
    admin_list = [s["tracking_id"] for s in client.get("/api/shipments", headers=admin_h).json()]
    assert {"SCAI-S2-1", "SCAI-S2-2", "SCAI-S2-3"}.issubset(set(admin_list))

    # 2, 3, 5. Unassigned operator & viewer cannot subscribe to WebSocket shipments and receive NO events
    with client.websocket_connect("/ws/events") as ws_op_null, client.websocket_connect(
        "/ws/events"
    ) as ws_v_null:
        ws_op_null.send_json({"token": issue_token(ctx["op_unassigned"])})
        assert ws_op_null.receive_json()["event"] == "ready"
        ws_v_null.send_json({"token": issue_token(ctx["viewer_unassigned"])})
        assert ws_v_null.receive_json()["event"] == "ready"

        ws_op_null.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-1"})
        assert ws_op_null.receive_json()["event"] == "subscription_denied"
        ws_v_null.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-1"})
        assert ws_v_null.receive_json()["event"] == "subscription_denied"

        asyncio.run(ws_service.publish("shipment:gps", "SCAI-S2-1"))
        ws_op_null.send_json({"action": "ping"})
        assert ws_op_null.receive_json()["event"] == "pong"
        ws_v_null.send_json({"action": "ping"})
        assert ws_v_null.receive_json()["event"] == "pong"

    # Non-admin cannot change warehouse assignments (403); invalid warehouse rejected (404)
    op_null_id = ctx["op_unassigned"].id
    assert (
        client.patch(
            f"/api/auth/users/{op_null_id}/warehouse",
            headers=op_wh1_h,
            json={"assigned_warehouse_id": ctx["wh1_id"]},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/auth/users/{op_null_id}/warehouse",
            headers=admin_h,
            json={"assigned_warehouse_id": 99999},
        ).status_code
        == 404
    )

    # 10 & 11. Admin assigns wh2 to op_unassigned -> immediate REST & WebSocket scope update, wh1 stays blocked
    assign_r = client.patch(
        f"/api/auth/users/{op_null_id}/warehouse",
        headers=admin_h,
        json={"assigned_warehouse_id": ctx["wh2_id"]},
    )
    assert assign_r.status_code == 200
    assert assign_r.json()["assigned_warehouse_id"] == ctx["wh2_id"]

    assert [s["tracking_id"] for s in client.get("/api/shipments", headers=op_null_h).json()] == [
        "SCAI-S2-2"
    ]
    assert client.get("/api/shipments/SCAI-S2-1", headers=op_null_h).status_code == 403
    assert client.get("/api/shipments/SCAI-S2-2", headers=op_null_h).status_code == 200

    # Reconnect reflects new wh2 scope and still blocks wh1
    with client.websocket_connect("/ws/events") as ws_re:
        ws_re.send_json({"token": issue_token(ctx["op_unassigned"])})
        assert ws_re.receive_json()["event"] == "ready"
        ws_re.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-1"})
        assert ws_re.receive_json()["event"] == "subscription_denied"
        ws_re.send_json({"action": "subscribe", "tracking_id": "SCAI-S2-2"})
        assert ws_re.receive_json()["event"] == "subscribed"

        asyncio.run(ws_service.publish("shipment:gps", "SCAI-S2-1"))
        asyncio.run(ws_service.publish("shipment:gps", "SCAI-S2-2"))
        assert ws_re.receive_json() == {"event": "shipment:gps", "tracking_id": "SCAI-S2-2"}
