"""Stage 3 Tests: Driver Calamity Reporting, Evidence Upload, Audit Lifecycle & Operator Alerts."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core import security
from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import (
    CustomerNotification,
    CustomerOrder,
    DisruptionAuditLog,
    DisruptionEvent,
    Shipment,
    User,
    Warehouse,
)
from app.services import disruptions as disruptions_service
from app.services import websocket as ws_service


@pytest.fixture()
def stage3_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "stage3_incidents.db"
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
    monkeypatch.setattr(disruptions_service, "EVIDENCE_STORAGE_DIR", tmp_path / "evidence")

    pw_hash = hasher.hash("TestPass123!")
    with SessionLocal() as db:
        wh1 = Warehouse(code="WH-S3-BLR", name="Bengaluru Hub", location="Bengaluru")
        wh2 = Warehouse(code="WH-S3-MYS", name="Mysuru Hub", location="Mysuru")
        db.add_all([wh1, wh2])
        db.flush()

        admin = User(username="s3_admin", password_hash=pw_hash, role="admin")
        op1 = User(
            username="s3_op1",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=wh1.id,
        )
        op2 = User(
            username="s3_op2",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=wh2.id,
        )
        op_null = User(
            username="s3_op_null",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=None,
        )
        drv1 = User(username="s3_drv1", password_hash=pw_hash, role="driver")
        drv2 = User(username="s3_drv2", password_hash=pw_hash, role="driver")
        cust = User(username="s3_cust", password_hash=pw_hash, role="customer")
        dist = User(username="s3_dist", password_hash=pw_hash, role="distributor")
        viewer = User(
            username="s3_viewer",
            password_hash=pw_hash,
            role="viewer",
            assigned_warehouse_id=wh1.id,
        )
        db.add_all([admin, op1, op2, op_null, drv1, drv2, cust, dist, viewer])
        db.flush()

        ord1 = CustomerOrder(
            order_number="ORD-S3-1",
            customer_user_id=cust.id,
            customer_ref="s3_cust",
            warehouse_id=wh1.id,
            status="CONFIRMED",
        )
        db.add(ord1)
        db.flush()

        s1 = Shipment(
            tracking_id="SCAI-S3-1",
            product_name="Electronics",
            quantity=100,
            origin="Bengaluru",
            destination="Mangaluru",
            current_location="Hassan",
            status="IN_TRANSIT",
            origin_warehouse_id=wh1.id,
            assigned_driver_id=drv1.id,
            order_id=ord1.id,
        )
        s2 = Shipment(
            tracking_id="SCAI-S3-2",
            product_name="Textiles",
            quantity=50,
            origin="Mysuru",
            destination="Udupi",
            current_location="Madikeri",
            status="IN_TRANSIT",
            origin_warehouse_id=wh2.id,
            assigned_driver_id=drv2.id,
        )
        db.add_all([s1, s2])
        db.commit()

    client = TestClient(app)
    try:
        yield (
            client,
            SessionLocal,
            {
                "admin": admin,
                "op1": op1,
                "op2": op2,
                "op_null": op_null,
                "drv1": drv1,
                "drv2": drv2,
                "cust": cust,
                "dist": dist,
                "viewer": viewer,
                "s1": s1,
                "s2": s2,
                "wh1_id": wh1.id,
                "wh2_id": wh2.id,
            },
        )
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _hdr(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user)}"}


def test_driver_reporting_rbac_validation_and_idempotency(stage3_env):
    client, SessionLocal, ctx = stage3_env
    drv1_h = _hdr(ctx["drv1"])
    drv2_h = _hdr(ctx["drv2"])

    valid_payload = {
        "shipment_id": ctx["s1"].id,
        "category": "LANDSLIDE",
        "severity_level": "CRITICAL",
        "title": "Shiradi Ghat Landslide",
        "description": "Heavy mudslide blocking both lanes near Sakleshpur.",
        "affected_location": "Sakleshpur, NH-75",
        "latitude": 12.9442,
        "longitude": 75.7866,
        "location_status": "GPS",
        "cargo_affected": True,
        "can_continue": False,
        "reported_affected_qty": 25,
        "idempotency_key": "idem-s3-landslide-1",
    }

    # Unauthenticated rejected
    assert client.post("/api/disruptions/report", json=valid_payload).status_code == 401

    # Non-driver roles (customer, distributor, viewer, operator) rejected (403)
    for role_key in ("cust", "dist", "viewer", "op1"):
        assert (
            client.post(
                "/api/disruptions/report",
                headers=_hdr(ctx[role_key]),
                json=valid_payload,
            ).status_code
            == 403
        )

    # Driver 2 cannot report against Driver 1's shipment (403)
    assert (
        client.post(
            "/api/disruptions/report",
            headers=drv2_h,
            json={**valid_payload, "idempotency_key": "idem-s3-unauth"},
        ).status_code
        == 403
    )

    # Validation errors
    assert (
        client.post(
            "/api/disruptions/report",
            headers=drv1_h,
            json={**valid_payload, "category": "ALIEN_INVASION", "idempotency_key": "v1"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/disruptions/report",
            headers=drv1_h,
            json={**valid_payload, "severity_level": "EXTREME", "idempotency_key": "v2"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/disruptions/report",
            headers=drv1_h,
            json={**valid_payload, "latitude": 99.0, "idempotency_key": "v3"},
        ).status_code
        == 422
    )
    future_ts = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert (
        client.post(
            "/api/disruptions/report",
            headers=drv1_h,
            json={**valid_payload, "occurred_at": future_ts, "idempotency_key": "v4"},
        ).status_code
        == 400
    )

    # Valid report succeeds (201) and is idempotent on retry
    r1 = client.post("/api/disruptions/report", headers=drv1_h, json=valid_payload)
    assert r1.status_code == 201
    inc_id = r1.json()["id"]
    assert r1.json()["lifecycle_status"] == "SUBMITTED"
    assert r1.json()["verification_status"] == "REPORTED"
    assert r1.json()["is_synthetic"] is False
    assert r1.json()["shipment_tracking_id"] == "SCAI-S3-1"

    r2 = client.post("/api/disruptions/report", headers=drv1_h, json=valid_payload)
    assert r2.status_code == 201
    assert r2.json()["id"] == inc_id

    # Driver 1 sees own report; Driver 2 sees none and gets 403 on detail
    assert len(client.get("/api/disruptions/my-reports", headers=drv1_h).json()) == 1
    assert client.get("/api/disruptions/my-reports", headers=drv2_h).json() == []
    assert client.get(f"/api/disruptions/{inc_id}", headers=drv2_h).status_code == 403

    # Verify only op1 (wh1) and admin received persisted notification — NOT op2, op_null, cust, dist
    with SessionLocal() as db:
        notifs = db.scalars(
            select(CustomerNotification).where(CustomerNotification.disruption_id == inc_id)
        ).all()
        recipient_ids = {n.recipient_user_id for n in notifs}
        assert recipient_ids == {ctx["admin"].id, ctx["op1"].id}


def test_evidence_upload_lifecycle_audit_and_ws_scoping(stage3_env):
    client, SessionLocal, ctx = stage3_env
    drv1_h = _hdr(ctx["drv1"])
    op1_h = _hdr(ctx["op1"])
    op2_h = _hdr(ctx["op2"])
    op_null_h = _hdr(ctx["op_null"])
    admin_h = _hdr(ctx["admin"])

    with client.websocket_connect("/ws/events") as ws_op1, client.websocket_connect(
        "/ws/events"
    ) as ws_op2, client.websocket_connect("/ws/events") as ws_cust:
        for sock, u in (
            (ws_op1, ctx["op1"]),
            (ws_op2, ctx["op2"]),
            (ws_cust, ctx["cust"]),
        ):
            sock.send_json({"token": issue_token(u)})
            assert sock.receive_json()["event"] == "ready"

        # Driver 1 submits incident
        rep = client.post(
            "/api/disruptions/report",
            headers=drv1_h,
            json={
                "shipment_id": ctx["s1"].id,
                "category": "FLOOD",
                "severity_level": "HIGH",
                "title": "Highway Flooding",
                "description": "Waterlogged bridge near Bantwal blocking truck movement.",
                "location_status": "UNKNOWN",
                "idempotency_key": "idem-s3-flood-1",
            },
        )
        assert rep.status_code == 201
        inc_id = rep.json()["id"]

        # Trigger WS broadcast for DISRUPTION_REPORTED and verify only op1 receives it
        asyncio.run(
            ws_service.publish_disruption_event(
                "DISRUPTION_REPORTED",
                disruption_id=inc_id,
                warehouse_id=ctx["wh1_id"],
                tracking_id="SCAI-S3-1",
                severity_level="HIGH",
                lifecycle_status="SUBMITTED",
            )
        )
        # op1 receives both the live persisted notification frame and DISRUPTION_REPORTED event
        notif_op1 = ws_op1.receive_json()
        assert notif_op1["event"] == "notification"
        assert notif_op1["notification"]["disruption_id"] == inc_id

        ev_op1 = ws_op1.receive_json()
        assert ev_op1["event"] == "DISRUPTION_REPORTED"
        assert ev_op1["disruption_id"] == inc_id

        for other in (ws_op2, ws_cust):
            other.send_json({"action": "ping"})
            assert other.receive_json()["event"] == "pong"

    # Evidence upload: reject executable, accept PNG, allow authorized download
    bad_up = client.post(
        f"/api/disruptions/{inc_id}/evidence",
        headers=drv1_h,
        files={"file": ("malware.exe", b"MZ...", "application/x-msdownload")},
    )
    assert bad_up.status_code == 400

    good_up = client.post(
        f"/api/disruptions/{inc_id}/evidence",
        headers=drv1_h,
        files={"file": ("flood_photo.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert good_up.status_code == 200
    assert good_up.json()["evidence_filename"] == "flood_photo.png"

    assert client.get(f"/api/disruptions/{inc_id}/evidence", headers=op1_h).status_code == 200
    assert client.get(f"/api/disruptions/{inc_id}/evidence", headers=op2_h).status_code == 403

    # Warehouse-scoped listing: op1 sees it, op2 and op_null see [], admin sees it
    assert len(client.get("/api/disruptions/incidents", headers=op1_h).json()) == 1
    assert client.get("/api/disruptions/incidents", headers=op2_h).json() == []
    assert client.get("/api/disruptions/incidents", headers=op_null_h).json() == []
    assert len(client.get("/api/disruptions/incidents", headers=admin_h).json()) == 1

    # Driver cannot transition lifecycle (403)
    assert (
        client.patch(
            f"/api/disruptions/{inc_id}/status",
            headers=drv1_h,
            json={"status": "RESOLVED"},
        ).status_code
        == 403
    )

    # Invalid transition SUBMITTED -> CLOSED fails (409)
    assert (
        client.patch(
            f"/api/disruptions/{inc_id}/status",
            headers=op1_h,
            json={"status": "CLOSED"},
        ).status_code
        == 409
    )

    # Valid lifecycle: SUBMITTED -> ACKNOWLEDGED -> INVESTIGATING -> RESOLVED -> CLOSED
    for st in ("ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "CLOSED"):
        r = client.patch(
            f"/api/disruptions/{inc_id}/status",
            headers=op1_h,
            json={"status": st, "notes": f"Transition to {st}"},
        )
        assert r.status_code == 200
        assert r.json()["lifecycle_status"] == st

    with SessionLocal() as db:
        logs = db.scalars(
            select(DisruptionAuditLog)
            .where(DisruptionAuditLog.disruption_id == inc_id)
            .order_by(DisruptionAuditLog.id.asc())
        ).all()
        # 1 SUBMITTED + 1 evidence + 4 status transitions = 6 audit entries
        assert len(logs) == 6
        assert [l.new_status for l in logs[-4:]] == [
            "ACKNOWLEDGED",
            "INVESTIGATING",
            "RESOLVED",
            "CLOSED",
        ]
