"""Stage 7 Tests: Stage 6 Hardening, Concurrency Safety, Security Isolation & Full Workflows."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
    Inventory,
    InventoryReservation,
    Product,
    Shipment,
    ShipmentEvent,
    ShipmentReconciliation,
    User,
    Warehouse,
)


@pytest.fixture()
def stage7_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "stage7_hardening.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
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
        code="WH-S7-BLR",
        name="Bengaluru Hub S7",
        location="Bengaluru, Karnataka, India",
        latitude=12.9716,
        longitude=77.5946,
    )
    db.add(wh)
    db.flush()

    prod = Product(
        sku="SKU-S7-100",
        name="Emergency Vaccines",
        category="Medical",
        unit="box",
        unit_cost=Decimal("50.00"),
    )
    db.add(prod)
    db.flush()

    inv = Inventory(
        product_id=prod.id,
        warehouse_id=wh.id,
        on_hand_qty=100,
        reserved_qty=0,
        damaged_qty=0,
        reorder_point=20,
        safety_stock=10,
    )
    db.add(inv)

    admin_user = User(
        username="admin_s7",
        password_hash=hasher.hash("Pass1234!"),
        role="admin",
    )
    op_user = User(
        username="op_s7",
        password_hash=hasher.hash("Pass1234!"),
        role="operator",
        assigned_warehouse_id=wh.id,
    )
    driver_user = User(
        username="drv_s7",
        password_hash=hasher.hash("Pass1234!"),
        role="driver",
    )
    cust_a = User(
        username="cust_a_s7",
        password_hash=hasher.hash("Pass1234!"),
        role="customer",
    )
    cust_b = User(
        username="cust_b_s7",
        password_hash=hasher.hash("Pass1234!"),
        role="customer",
    )
    viewer_user = User(
        username="viewer_s7",
        password_hash=hasher.hash("Pass1234!"),
        role="viewer",
        assigned_warehouse_id=wh.id,
    )
    db.add_all([admin_user, op_user, driver_user, cust_a, cust_b, viewer_user])
    db.commit()

    yield {
        "client": TestClient(app),
        "db_factory": TestingSessionLocal,
        "wh_id": wh.id,
        "prod_id": prod.id,
        "inv_id": inv.id,
        "admin_token": issue_token(admin_user),
        "op_token": issue_token(op_user),
        "driver_token": issue_token(driver_user),
        "driver_id": driver_user.id,
        "cust_a_token": issue_token(cust_a),
        "cust_a_id": cust_a.id,
        "cust_b_token": issue_token(cust_b),
        "cust_b_id": cust_b.id,
        "viewer_token": issue_token(viewer_user),
    }

    app.dependency_overrides.clear()
    db.close()
    engine.dispose()


def test_stage7_loading_arithmetic_post_dispatch_lock_and_correction(stage7_env):
    client = stage7_env["client"]
    op_h = {"Authorization": f"Bearer {stage7_env['op_token']}"}
    drv_h = {"Authorization": f"Bearer {stage7_env['driver_token']}"}

    r_ship = client.post(
        "/api/shipments",
        headers=op_h,
        json={
            "product_name": "Emergency Vaccines",
            "quantity": 50,
            "origin": "Bengaluru Hub S7",
            "destination": "Mangaluru",
            "origin_warehouse_id": stage7_env["wh_id"],
            "assigned_driver_id": stage7_env["driver_id"],
        },
    )
    assert r_ship.status_code == 201
    tid = r_ship.json()["tracking_id"]

    # Negative loading rejected (422)
    assert client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers=drv_h,
        json={"loaded_qty": -1, "damaged_qty": 0, "missing_qty": 0},
    ).status_code == 422

    # Sum > quantity rejected (400)
    assert client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers=drv_h,
        json={"loaded_qty": 45, "damaged_qty": 5, "missing_qty": 1},
    ).status_code == 400

    # Initial driver loading confirmation succeeds
    assert client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers=drv_h,
        json={"loaded_qty": 50, "damaged_qty": 0, "missing_qty": 0},
    ).status_code == 200

    # Driver cannot overwrite loading confirmation after initial confirmation
    assert client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers=drv_h,
        json={"loaded_qty": 48, "damaged_qty": 2, "missing_qty": 0},
    ).status_code == 409

    # Dispatch shipment
    assert client.patch(
        f"/api/shipments/{tid}/status",
        headers=drv_h,
        json={"status": "DISPATCHED", "location": "Bengaluru Hub S7"},
    ).status_code == 200

    # Operator correction without reason is rejected (400)
    assert client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers=op_h,
        json={"loaded_qty": 48, "damaged_qty": 2, "missing_qty": 0},
    ).status_code == 400

    # Authorized operator correction with reason preserves original LOADING_CONFIRMED and appends LOADING_CORRECTION
    assert client.post(
        f"/api/shipments/{tid}/confirm-loading",
        headers=op_h,
        json={
            "loaded_qty": 48,
            "damaged_qty": 2,
            "missing_qty": 0,
            "remarks": "Dock recount verified 2 damaged cartons",
        },
    ).status_code == 200

    events = client.get(f"/api/shipments/{tid}/custody", headers=op_h).json()
    ev_types = [e["event_type"] for e in events]
    assert "LOADING_CONFIRMED" in ev_types
    assert "LOADING_CORRECTION" in ev_types


def test_stage7_concurrent_reservations_never_oversell(stage7_env):
    client = stage7_env["client"]
    cust_a_h = {"Authorization": f"Bearer {stage7_env['cust_a_token']}"}
    cust_b_h = {"Authorization": f"Bearer {stage7_env['cust_b_token']}"}

    def place(headers, qty, key):
        return client.post(
            "/api/orders",
            headers=headers,
            json={
                "items": [{"product_id": stage7_env["prod_id"], "quantity": qty}],
                "warehouse_id": stage7_env["wh_id"],
                "idempotency_key": key,
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(place, cust_a_h, 80, "s7-conc-a")
        f2 = pool.submit(place, cust_b_h, 50, "s7-conc-b")
        r1 = f1.result()
        r2 = f2.result()

    assert r1.status_code == 201
    assert r2.status_code == 201

    with stage7_env["db_factory"]() as db:
        inv = db.get(Inventory, stage7_env["inv_id"])
        assert inv.reserved_qty <= 100
        active_res = sum(
            r.reserved_qty
            for r in db.scalars(
                select(InventoryReservation).where(
                    InventoryReservation.inventory_id == inv.id,
                    InventoryReservation.status == "ACTIVE",
                )
            ).all()
        )
        assert active_res == inv.reserved_qty
        assert active_res <= 100


def test_stage7_workflow_a_and_d_reconciliation_and_isolation(stage7_env):
    client = stage7_env["client"]
    op_h = {"Authorization": f"Bearer {stage7_env['op_token']}"}
    drv_h = {"Authorization": f"Bearer {stage7_env['driver_token']}"}
    cust_a_h = {"Authorization": f"Bearer {stage7_env['cust_a_token']}"}
    cust_b_h = {"Authorization": f"Bearer {stage7_env['cust_b_token']}"}
    viewer_h = {"Authorization": f"Bearer {stage7_env['viewer_token']}"}

    # Viewer cannot mutate shipments
    assert client.post(
        "/api/shipments",
        headers=viewer_h,
        json={
            "product_name": "Emergency Vaccines",
            "quantity": 10,
            "origin": "Bengaluru Hub S7",
            "destination": "Mysuru",
        },
    ).status_code == 403

    # Workflow A: Customer A places order for 20 units
    r_ord = client.post(
        "/api/orders",
        headers=cust_a_h,
        json={
            "items": [{"product_id": stage7_env["prod_id"], "quantity": 20}],
            "warehouse_id": stage7_env["wh_id"],
            "idempotency_key": "s7-wf-a",
            "delivery_address": "Mangaluru, Karnataka",
        },
    )
    assert r_ord.status_code == 201
    ord_id = r_ord.json()["id"]

    # Customer B cannot access Customer A's order, summary, or confirm delivery
    assert client.get(f"/api/orders/{ord_id}", headers=cust_b_h).status_code == 403
    assert client.get(f"/api/orders/{ord_id}/fulfilment-summary", headers=cust_b_h).status_code == 403
    assert client.post(
        f"/api/orders/{ord_id}/confirm-delivery",
        headers=cust_b_h,
        json={"confirmation_status": "CONFIRMED_OK", "reported_good_qty": 20},
    ).status_code == 403

    # Duplicate delivery confirmation is idempotent; impossible qty rejected
    assert client.post(
        f"/api/orders/{ord_id}/confirm-delivery",
        headers=cust_a_h,
        json={"confirmation_status": "CONFIRMED_OK", "reported_good_qty": 99},
    ).status_code == 400

    c1 = client.post(
        f"/api/orders/{ord_id}/confirm-delivery",
        headers=cust_a_h,
        json={"confirmation_status": "CONFIRMED_OK", "reported_good_qty": 20},
    )
    c2 = client.post(
        f"/api/orders/{ord_id}/confirm-delivery",
        headers=cust_a_h,
        json={"confirmation_status": "CONFIRMED_OK", "reported_good_qty": 20},
    )
    assert c1.status_code == 201 and c2.status_code == 201
    assert c1.json()["id"] == c2.json()["id"]

    # Workflow D: 1,000 units dispatched -> 930 good, 50 damaged, 20 missing
    r_ship_d = client.post(
        "/api/shipments",
        headers=op_h,
        json={
            "product_name": "Emergency Vaccines",
            "quantity": 1000,
            "origin": "Bengaluru Hub S7",
            "destination": "Mangaluru",
            "origin_warehouse_id": stage7_env["wh_id"],
            "assigned_driver_id": stage7_env["driver_id"],
        },
    )
    assert r_ship_d.status_code == 201
    tid_d = r_ship_d.json()["tracking_id"]
    sid_d = r_ship_d.json()["id"]

    assert client.patch(
        f"/api/shipments/{tid_d}/status",
        headers=drv_h,
        json={"status": "DISPATCHED", "location": "Bengaluru Hub S7"},
    ).status_code == 200
    assert client.patch(
        f"/api/shipments/{tid_d}/status",
        headers=drv_h,
        json={"status": "IN_TRANSIT", "location": "Hassan"},
    ).status_code == 200
    assert client.patch(
        f"/api/shipments/{tid_d}/status",
        headers=drv_h,
        json={"status": "ARRIVED", "location": "Mangaluru"},
    ).status_code == 200

    # Create manifest & record 930 good + 50 damaged, finalize missing=20
    r_man = client.post(
        "/api/reconciliation/manifests",
        headers=op_h,
        json={
            "shipment_id": sid_d,
            "product_id": stage7_env["prod_id"],
            "warehouse_id": stage7_env["wh_id"],
            "expected_qty": 1000,
            "loaded_qty": 1000,
        },
    )
    assert r_man.status_code == 201
    man_id = r_man.json()["id"]

    r_rec = client.post(
        "/api/reconciliation/receipts",
        headers=op_h,
        json={
            "manifest_id": man_id,
            "good_received_qty": 930,
            "damaged_received_qty": 50,
            "rejected_qty": 0,
            "finalize_reconciliation": True,
            "discrepancy_reason": "Shortage at destination unloading",
            "idempotency_key": "s7-wf-d-rec",
        },
    )
    assert r_rec.status_code == 201
    recon_data = r_rec.json()["reconciliation"]
    assert recon_data["loaded_qty"] == 1000
    assert recon_data["total_good_received"] == 930
    assert recon_data["total_damaged_received"] == 50
    assert recon_data["missing_qty"] == 20
    assert recon_data["remaining_qty"] == 0


def test_stage7_what_if_simulation_isolation(stage7_env):
    client = stage7_env["client"]
    op_h = {"Authorization": f"Bearer {stage7_env['op_token']}"}

    with stage7_env["db_factory"]() as db:
        inv_before = db.get(Inventory, stage7_env["inv_id"]).on_hand_qty
        orders_before = len(db.scalars(select(CustomerOrder)).all())
        ships_before = len(db.scalars(select(Shipment)).all())

    def run_sim(idx: int):
        return client.post(
            "/api/simulations",
            headers=op_h,
            json={
                "scenario_type": "WAREHOUSE_LOSS",
                "title": f"Concurrent Warehouse Loss Sim {idx}",
                "parameters": {"warehouse_id": stage7_env["wh_id"], "loss_pct": 40},
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        s1 = pool.submit(run_sim, 1).result()
        s2 = pool.submit(run_sim, 2).result()

    assert s1.status_code == 201 and s2.status_code == 201
    assert s1.json()["is_simulated"] is True

    with stage7_env["db_factory"]() as db:
        assert db.get(Inventory, stage7_env["inv_id"]).on_hand_qty == inv_before
        assert len(db.scalars(select(CustomerOrder)).all()) == orders_before
        assert len(db.scalars(select(Shipment)).all()) == ships_before
