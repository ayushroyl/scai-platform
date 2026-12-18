"""Phase 8 tests: Multi-Role Notification System, WebSocket Delivery, RBAC & Concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import (
    CustomerNotification,
    CustomerOrder,
    DistributorProductInventory,
    Inventory,
    PartnerDistributor,
    Product,
    Shipment,
    User,
    Warehouse,
)
from app.models.inventory import utcnow
from app.services.notifications import emit_notification, set_external_provider_hooks


@pytest.fixture()
def phase8_env(tmp_path: Path):
    db_path = tmp_path / "phase8_test.db"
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
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db

    with SessionLocal() as db:
        pw = hasher.hash("TestPass123!")
        op = User(username="op8@scai.ai", password_hash=pw, role="operator")
        cust1 = User(username="cust8a@scai.ai", password_hash=pw, role="customer")
        cust2 = User(username="cust8b@scai.ai", password_hash=pw, role="customer")
        dist_u1 = User(username="dist8a@scai.ai", password_hash=pw, role="distributor")
        dist_u2 = User(username="dist8b@scai.ai", password_hash=pw, role="distributor")
        viewer = User(username="view8@scai.ai", password_hash=pw, role="viewer")
        db.add_all([op, cust1, cust2, dist_u1, dist_u2, viewer])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Widget P8", unit_cost=Decimal("10.00"))
        wh = Warehouse(code="WH-P8-1", name="Central P8", location="Bengaluru")
        db.add_all([prod, wh])
        db.flush()

        inv = Inventory(
            product_id=prod.id,
            warehouse_id=wh.id,
            on_hand_qty=10,
            reserved_qty=0,
            damaged_qty=0,
            available_stock=10,
        )
        db.add(inv)
        db.flush()

        dist1 = PartnerDistributor(
            distributor_code="DIST-P8-A",
            name="Partner A",
            location="Chennai",
            owner_user_id=dist_u1.id,
            partnership_status="ACTIVE",
            reliability_score=0.95,
            last_verified_at=utcnow(),
        )
        dist2 = PartnerDistributor(
            distributor_code="DIST-P8-B",
            name="Partner B",
            location="Pune",
            owner_user_id=dist_u2.id,
            partnership_status="ACTIVE",
            reliability_score=0.90,
            last_verified_at=utcnow(),
        )
        db.add_all([dist1, dist2])
        db.flush()

        d_inv1 = DistributorProductInventory(
            distributor_id=dist1.id,
            product_id=prod.id,
            physical_stock=50,
            reserved_stock=0,
            damaged_stock=0,
            available_stock=50,
            unit_price=Decimal("12.00"),
            lead_time_days=2,
            last_verified_at=utcnow(),
        )
        db.add(d_inv1)
        db.commit()

        tokens = {
            "op": issue_token(op),
            "cust1": issue_token(cust1),
            "cust2": issue_token(cust2),
            "dist1": issue_token(dist_u1),
            "dist2": issue_token(dist_u2),
            "viewer": issue_token(viewer),
        }
        ids = {
            "op_id": op.id,
            "cust1_id": cust1.id,
            "cust2_id": cust2.id,
            "dist_u1_id": dist_u1.id,
            "dist_u2_id": dist_u2.id,
            "prod_id": prod.id,
            "wh_id": wh.id,
            "inv_id": inv.id,
            "dist1_id": dist1.id,
            "d_inv1_id": d_inv1.id,
        }

    client = TestClient(app)
    yield client, SessionLocal, tokens, ids
    set_external_provider_hooks(email_hook=None, sms_hook=None)
    app.dependency_overrides.clear()


def test_lifecycle_notifications_and_rbac_isolation(phase8_env):
    """A & C: Order, distributor, disruption, and reconciliation notifications + strict ownership/RBAC."""
    client, SessionLocal, tokens, ids = phase8_env
    c1_h = {"Authorization": f"Bearer {tokens['cust1']}"}
    c2_h = {"Authorization": f"Bearer {tokens['cust2']}"}
    op_h = {"Authorization": f"Bearer {tokens['op']}"}
    d1_h = {"Authorization": f"Bearer {tokens['dist1']}"}
    d2_h = {"Authorization": f"Bearer {tokens['dist2']}"}
    v_h = {"Authorization": f"Bearer {tokens['viewer']}"}

    # Customer 1 places an order (partial allocation: 10 available, 15 requested -> shortage 5)
    ord_res = client.post(
        "/api/orders",
        headers=c1_h,
        json={
            "warehouse_id": ids["wh_id"],
            "idempotency_key": "ord-p8-1",
            "items": [{"product_id": ids["prod_id"], "quantity": 15}],
        },
    )
    assert ord_res.status_code == 201
    order_id = ord_res.json()["id"]

    # Customer 1 sees own notification; Customer 2 sees 0 and cannot read Customer 1's notification
    c1_list = client.get("/api/notifications", headers=c1_h).json()
    assert c1_list["total"] >= 1
    assert c1_list["unread_count"] >= 1
    notif_id = c1_list["items"][0]["id"]
    assert c1_list["items"][0]["external_status"] == "NOT_CONFIGURED"

    assert client.get("/api/notifications", headers=c2_h).json()["total"] == 0
    assert client.get(f"/api/notifications/{notif_id}", headers=c2_h).status_code == 403
    assert client.patch(f"/api/notifications/{notif_id}/read", headers=c2_h).status_code == 403

    # Viewer cannot mark read, update preferences, or retry
    assert client.patch(f"/api/notifications/{notif_id}/read", headers=v_h).status_code == 403
    assert client.patch("/api/notifications/preferences", headers=v_h, json={"min_priority": "HIGH"}).status_code == 403
    assert client.post(f"/api/notifications/{notif_id}/retry", headers=v_h).status_code == 403

    # Operator creates backup sourcing request -> Distributor 1 receives notification, Distributor 2 does NOT
    bsr_res = client.post(
        "/api/sourcing-requests",
        headers=op_h,
        json={
            "order_id": order_id,
            "distributor_inventory_id": ids["d_inv1_id"],
            "requested_qty": 5,
            "idempotency_key": "bsr-p8-1",
        },
    )
    assert bsr_res.status_code == 201
    d1_notifs = client.get("/api/notifications/distributor", headers=d1_h).json()
    d2_notifs = client.get("/api/notifications/distributor", headers=d2_h).json()
    assert len(d1_notifs) >= 1
    assert d1_notifs[0]["event_type"] == "DISTRIBUTOR_SOURCING_REQUESTED"
    assert len(d2_notifs) == 0

    # Mark read & mark all read
    read_res = client.patch(f"/api/notifications/{notif_id}/read", headers=c1_h)
    assert read_res.status_code == 200
    assert read_res.json()["is_read"] is True
    assert client.patch("/api/notifications/read-all", headers=c1_h).status_code == 200
    assert client.get("/api/notifications/unread-count", headers=c1_h).json()["unread_count"] == 0


def test_idempotency_external_failure_retry_and_rollback(phase8_env):
    """B & D: Duplicate event idempotency, external provider failure/retry exhaustion, and rollback safety."""
    client, SessionLocal, tokens, ids = phase8_env
    op_h = {"Authorization": f"Bearer {tokens['op']}"}
    c1_h = {"Authorization": f"Bearer {tokens['cust1']}"}

    # Enable email preference with valid email; configure failing external hook
    pref_res = client.patch(
        "/api/notifications/preferences",
        headers=c1_h,
        json={"email_enabled": True, "email_address": "cust8a@scai.ai"},
    )
    assert pref_res.status_code == 200

    set_external_provider_hooks(email_hook=lambda _to, _t, _m: (False, "SMTP 503 Unavailable"))

    with SessionLocal() as db:
        n1 = emit_notification(
            db,
            recipient_user_id=ids["cust1_id"],
            recipient_role="customer",
            event_type="SHIPMENT_DELAYED",
            title="Shipment Delay Detected",
            message="Order delayed due to weather.",
            idempotency_key="idem-p8-delay-1",
            auto_commit=True,
        )
        n2 = emit_notification(
            db,
            recipient_user_id=ids["cust1_id"],
            recipient_role="customer",
            event_type="SHIPMENT_DELAYED",
            title="Shipment Delay Detected",
            message="Order delayed due to weather.",
            idempotency_key="idem-p8-delay-1",
            auto_commit=True,
        )
        assert n1 is not None and n2 is not None
        assert n1.id == n2.id
        n1_id = n1.id
        assert n1.delivery_status == "FAILED"
        assert n1.last_delivery_error == "SMTP 503 Unavailable"

        # Rolled-back transaction must NOT persist a notification
        emit_notification(
            db,
            recipient_user_id=ids["cust1_id"],
            recipient_role="customer",
            event_type="ORDER_CONFIRMED",
            title="Should Rollback",
            message="Rolled back tx",
            idempotency_key="idem-p8-rollback",
            auto_commit=False,
        )
        db.rollback()
        assert (
            db.scalar(
                select(CustomerNotification).where(
                    CustomerNotification.idempotency_key == "idem-p8-rollback"
                )
            )
            is None
        )

    # Operator retries failed notification without duplicating row; exhausts at max_attempts=3
    r1 = client.post(f"/api/notifications/{n1_id}/retry", headers=op_h)
    assert r1.status_code == 200
    assert r1.json()["delivery_attempts"] == 2
    assert r1.json()["delivery_status"] == "FAILED"

    r2 = client.post(f"/api/notifications/{n1_id}/retry", headers=op_h)
    assert r2.status_code == 200
    assert r2.json()["delivery_attempts"] == 3

    r3 = client.post(f"/api/notifications/{n1_id}/retry", headers=op_h)
    assert r3.status_code == 409


def test_websocket_auth_isolation_and_reconnect_retrieval(phase8_env):
    """C & D: Unauthenticated WS rejected; user-scoped WS delivery; missed notifications retrieved on reconnect."""
    client, SessionLocal, tokens, ids = phase8_env

    # Unauthenticated WS rejected
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/events") as ws:
            ws.send_json({"token": "invalid.jwt.token"})
            ws.receive_json()

    # Connect Customer 1 on WS; Customer 2 should NOT receive Customer 1's notification
    with client.websocket_connect("/ws/events") as ws1:
        ws1.send_json({"token": tokens["cust1"]})
        ready = ws1.receive_json()
        assert ready["event"] == "ready"
        assert ready["user_id"] == ids["cust1_id"]

        with SessionLocal() as db:
            emit_notification(
                db,
                recipient_user_id=ids["cust1_id"],
                recipient_role="customer",
                event_type="SHIPMENT_ETA_UPDATED",
                title="Updated Delivery Estimate",
                message="Your updated estimated delivery date is 22 December.",
                idempotency_key="ws-p8-c1",
                auto_commit=True,
            )

        frame = ws1.receive_json()
        assert frame["event"] == "notification"
        assert frame["notification"]["recipient_user_id"] == ids["cust1_id"]
        assert frame["notification"]["title"] == "Updated Delivery Estimate"

    # Reconnect / missed notification retrieval via REST
    missed = client.get(
        "/api/notifications",
        headers={"Authorization": f"Bearer {tokens['cust1']}"},
    ).json()
    assert any(n["title"] == "Updated Delivery Estimate" for n in missed["items"])


def test_concurrent_notifications_and_inventory_reservation_safety(phase8_env):
    """E: Concurrent duplicate notifications + concurrent order reservations never oversell 10 units."""
    client, SessionLocal, tokens, ids = phase8_env
    c1_h = {"Authorization": f"Bearer {tokens['cust1']}"}
    c2_h = {"Authorization": f"Bearer {tokens['cust2']}"}

    def _place_order(headers, idx: int):
        return client.post(
            "/api/orders",
            headers=headers,
            json={
                "warehouse_id": ids["wh_id"],
                "idempotency_key": f"conc-p8-ord-{idx}",
                "items": [{"product_id": ids["prod_id"], "quantity": 8}],
            },
        )

    def _emit_dup():
        with SessionLocal() as db:
            return emit_notification(
                db,
                recipient_user_id=ids["op_id"],
                recipient_role="operator",
                event_type="DISRUPTION_VERIFIED",
                title="Critical Disruption",
                message="Concurrent duplicate test",
                idempotency_key="conc-p8-dup-notif",
                auto_commit=True,
            )

    with ThreadPoolExecutor(max_workers=4) as pool:
        f_o1 = pool.submit(_place_order, c1_h, 1)
        f_o2 = pool.submit(_place_order, c2_h, 2)
        f_n1 = pool.submit(_emit_dup)
        f_n2 = pool.submit(_emit_dup)
        o1, o2 = f_o1.result(), f_o2.result()
        n1, n2 = f_n1.result(), f_n2.result()

    assert o1.status_code == 201 and o2.status_code == 201
    total_allocated = o1.json()["total_allocated_qty"] + o2.json()["total_allocated_qty"]
    assert total_allocated <= 10

    assert n1 is not None and n2 is not None
    assert n1.id == n2.id
    with SessionLocal() as db:
        dups = list(
            db.scalars(
                select(CustomerNotification).where(
                    CustomerNotification.idempotency_key == "conc-p8-dup-notif"
                )
            ).all()
        )
        assert len(dups) == 1
