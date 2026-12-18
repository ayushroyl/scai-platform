"""Stage 6 Tests: Customer Experience, Chain-of-Custody, Loading Confirmation & Delivery Verification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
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
    CustomerDeliveryConfirmation,
    CustomerNotification,
    CustomerOrder,
    CustomerOrderItem,
    Product,
    Shipment,
    ShipmentEvent,
    ShipmentManifest,
    ShipmentReconciliation,
    User,
    Warehouse,
)


@pytest.fixture()
def stage6_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "stage6_custody.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(security, "SessionLocal", TestingSessionLocal)

    db = TestingSessionLocal()
    wh = Warehouse(
        code="WH-BLR-S6",
        name="Bengaluru Hub S6",
        location="Bengaluru, Karnataka, India",
        latitude=12.9716,
        longitude=77.5946,
    )
    db.add(wh)
    db.flush()

    prod = Product(
        sku="SKU-S6-001",
        name="Medical Kits",
        category="Healthcare",
        unit="box",
        unit_cost=Decimal("100.00"),
    )
    db.add(prod)
    db.flush()

    op_user = User(
        username="op_s6",
        password_hash=hasher.hash("Pass1234!"),
        role="operator",
        assigned_warehouse_id=wh.id,
    )
    driver_user = User(
        username="drv_s6",
        password_hash=hasher.hash("Pass1234!"),
        role="driver",
    )
    other_driver = User(
        username="drv_other_s6",
        password_hash=hasher.hash("Pass1234!"),
        role="driver",
    )
    cust1 = User(
        username="cust1_s6",
        password_hash=hasher.hash("Pass1234!"),
        role="customer",
    )
    cust2 = User(
        username="cust2_s6",
        password_hash=hasher.hash("Pass1234!"),
        role="customer",
    )
    db.add_all([op_user, driver_user, other_driver, cust1, cust2])
    db.flush()

    orig_eta = datetime.now(timezone.utc) + timedelta(days=3)
    rev_eta = orig_eta + timedelta(days=2)
    order1 = CustomerOrder(
        order_number="ORD-S6-001",
        customer_user_id=cust1.id,
        customer_ref="CUST-S6-1",
        warehouse_id=wh.id,
        status="DISPATCHED",
        original_eta=orig_eta,
        updated_eta=rev_eta,
        eta_revision_reason="Highway detour via Hassan",
        eta_revised_at=datetime.now(timezone.utc),
        eta_source="RECOVERY_PLAN",
        delivery_address="Mangaluru, Karnataka",
    )
    db.add(order1)
    db.flush()
    db.add(
        CustomerOrderItem(
            order_id=order1.id,
            product_id=prod.id,
            ordered_qty=100,
            allocated_qty=100,
            shortage_qty=0,
            unit_price=Decimal("100.00"),
        )
    )

    ship_orig = Shipment(
        tracking_id="SCAI-S6-ORIG",
        product_name="Medical Kits",
        quantity=60,
        origin="Bengaluru Hub S6",
        destination="Mangaluru, Karnataka",
        current_location="Bengaluru Hub S6",
        status="CREATED",
        order_id=order1.id,
        origin_warehouse_id=wh.id,
        assigned_driver_id=driver_user.id,
        expected_delivery=orig_eta,
        revised_eta=rev_eta,
    )
    ship_repl = Shipment(
        tracking_id="SCAI-S6-REPL",
        product_name="Medical Kits",
        quantity=40,
        origin="Mysuru Distributor",
        destination="Mangaluru, Karnataka",
        current_location="Mangaluru, Karnataka",
        status="DELIVERED",
        order_id=order1.id,
        origin_warehouse_id=wh.id,
        is_replacement=True,
        expected_delivery=orig_eta,
        revised_eta=rev_eta,
        delivered_at=datetime.now(timezone.utc),
    )
    db.add_all([ship_orig, ship_repl])
    db.flush()

    manifest = ShipmentManifest(
        manifest_number="MAN-S6-REPL",
        shipment_id=ship_repl.id,
        expected_qty=40,
        loaded_qty=40,
    )
    db.add(manifest)
    db.flush()

    db.add(
        ShipmentReconciliation(
            shipment_id=ship_repl.id,
            manifest_id=manifest.id,
            loaded_qty=40,
            total_good_received=35,
            total_damaged_received=3,
            missing_qty=2,
            remaining_qty=0,
            investigation_status="DISCREPANCY_DETECTED",
        )
    )

    # One customer-visible event + one internal operator-only event
    db.add_all([
        ShipmentEvent(
            shipment_id=ship_orig.id,
            previous_status=None,
            new_status="CREATED",
            location="Bengaluru Hub S6",
            remarks="Internal dock staging note: bay 4",
            updated_by=op_user.id,
            event_type="MANIFEST_CREATED",
            actor_role="operator",
            is_customer_visible=True,
        ),
        ShipmentEvent(
            shipment_id=ship_orig.id,
            previous_status="CREATED",
            new_status="CREATED",
            location="Bengaluru Hub S6",
            remarks="Internal supplier audit comment",
            updated_by=op_user.id,
            event_type="INTERNAL_AUDIT",
            actor_role="operator",
            is_customer_visible=False,
        ),
    ])
    db.commit()

    yield {
        "client": TestClient(app),
        "db_factory": TestingSessionLocal,
        "op_token": issue_token(op_user),
        "driver_token": issue_token(driver_user),
        "other_driver_token": issue_token(other_driver),
        "cust1_token": issue_token(cust1),
        "cust2_token": issue_token(cust2),
        "order1_id": order1.id,
        "ship_orig_id": ship_orig.id,
        "ship_orig_tid": ship_orig.tracking_id,
        "ship_repl_id": ship_repl.id,
    }

    app.dependency_overrides.clear()
    db.close()
    engine.dispose()


def test_driver_loading_confirmation_and_validation(stage6_env):
    client = stage6_env["client"]
    tid = stage6_env["ship_orig_tid"]

    # Unassigned driver is rejected
    r_unauth = client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers={"Authorization": f"Bearer {stage6_env['other_driver_token']}"},
        json={"loaded_qty": 60, "damaged_qty": 0, "missing_qty": 0},
    )
    assert r_unauth.status_code == 403

    # Over-quantity rejected
    r_over = client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers={"Authorization": f"Bearer {stage6_env['driver_token']}"},
        json={"loaded_qty": 55, "damaged_qty": 5, "missing_qty": 5},
    )
    assert r_over.status_code == 400

    # Valid loading confirmation with discrepancy alerts operators
    r_ok = client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers={"Authorization": f"Bearer {stage6_env['driver_token']}"},
        json={
            "loaded_qty": 58,
            "damaged_qty": 2,
            "missing_qty": 0,
            "location": "Bengaluru Hub S6",
            "remarks": "2 boxes crushed on dock",
        },
    )
    assert r_ok.status_code == 200

    with stage6_env["db_factory"]() as db:
        ev = db.scalar(
            select(ShipmentEvent).where(
                ShipmentEvent.shipment_id == stage6_env["ship_orig_id"],
                ShipmentEvent.event_type == "LOADING_CONFIRMED",
            )
        )
        assert ev is not None
        assert ev.actor_role == "driver"
        assert ev.verification_status == "DISCREPANCY_REPORTED"

        notif = db.scalar(
            select(CustomerNotification).where(
                CustomerNotification.event_type == "LOADING_DISCREPANCY",
                CustomerNotification.shipment_id == stage6_env["ship_orig_id"],
            )
        )
        assert notif is not None


def test_customer_safe_custody_timeline_and_ownership(stage6_env):
    client = stage6_env["client"]
    tid = stage6_env["ship_orig_tid"]

    # Another customer cannot view custody timeline
    r_other = client.get(
        f"/api/shipments/{tid}/custody",
        headers={"Authorization": f"Bearer {stage6_env['cust2_token']}"},
    )
    assert r_other.status_code == 403

    # Owning customer sees only customer_visible events, with internal remarks masked
    r_cust = client.get(
        f"/api/shipments/{tid}/custody",
        headers={"Authorization": f"Bearer {stage6_env['cust1_token']}"},
    )
    assert r_cust.status_code == 200
    events = r_cust.json()
    assert len(events) == 1
    assert events[0]["event_type"] == "MANIFEST_CREATED"
    assert events[0]["remarks"] is None

    # Operator sees all events including internal audit event and remarks
    r_op = client.get(
        f"/api/shipments/{tid}/custody",
        headers={"Authorization": f"Bearer {stage6_env['op_token']}"},
    )
    assert r_op.status_code == 200
    op_events = r_op.json()
    assert len(op_events) == 2
    assert any(e["event_type"] == "INTERNAL_AUDIT" and e["remarks"] for e in op_events)


def test_fulfilment_summary_eta_transparency_and_delivery_confirmation(stage6_env):
    client = stage6_env["client"]
    oid = stage6_env["order1_id"]

    # Another customer cannot access order fulfilment summary
    r_other = client.get(
        f"/api/orders/{oid}/fulfilment-summary",
        headers={"Authorization": f"Bearer {stage6_env['cust2_token']}"},
    )
    assert r_other.status_code == 403

    # Owning customer gets aggregated multi-shipment + reconciliation + ETA transparency
    r_sum = client.get(
        f"/api/orders/{oid}/fulfilment-summary",
        headers={"Authorization": f"Bearer {stage6_env['cust1_token']}"},
    )
    assert r_sum.status_code == 200
    data = r_sum.json()
    assert data["ordered_qty"] == 100
    assert data["delivered_good_qty"] == 35
    assert data["damaged_qty"] == 3
    assert data["missing_qty"] == 2
    assert len(data["shipments"]) == 2
    assert data["eta_transparency"]["is_eta_revised"] is True
    assert data["eta_transparency"]["eta_revision_reason"] == "Highway detour via Hassan"
    assert data["eta_transparency"]["original_eta"] is not None
    assert data["eta_transparency"]["updated_eta"] is not None

    # Customer reports discrepancy on replacement shipment: flags discrepancy & alerts operators,
    # while preserving ShipmentReconciliation and NOT marking order as DELIVERED.
    r_conf = client.post(
        f"/api/orders/{oid}/confirm-delivery",
        headers={"Authorization": f"Bearer {stage6_env['cust1_token']}"},
        json={
            "shipment_id": stage6_env["ship_repl_id"],
            "confirmation_status": "QUANTITY_DISCREPANCY",
            "reported_good_qty": 30,
            "reported_damaged_qty": 5,
            "reported_missing_qty": 5,
            "notes": "5 fewer usable boxes than expected",
        },
    )
    assert r_conf.status_code == 201
    conf = r_conf.json()
    assert conf["discrepancy_flagged"] is True

    with stage6_env["db_factory"]() as db:
        order = db.get(CustomerOrder, oid)
        assert order.status == "DISPATCHED"
        recon = db.scalar(
            select(ShipmentReconciliation).where(
                ShipmentReconciliation.shipment_id == stage6_env["ship_repl_id"]
            )
        )
        assert recon.total_good_received == 35  # Preserved!
        saved_conf = db.get(CustomerDeliveryConfirmation, conf["id"])
        assert saved_conf is not None and saved_conf.discrepancy_flagged is True
        notif = db.scalar(
            select(CustomerNotification).where(
                CustomerNotification.event_type == "CUSTOMER_DELIVERY_DISCREPANCY",
                CustomerNotification.order_id == oid,
            )
        )
        assert notif is not None
