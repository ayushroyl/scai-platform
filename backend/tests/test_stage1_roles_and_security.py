"""Stage 1 Tests: Six-role RBAC, Admin/Operator separation, Driver assignment & ownership isolation."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import Shipment, User, Warehouse


@pytest.fixture()
def rbac_env(tmp_path: Path):
    db_path = tmp_path / "stage1_rbac.db"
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

    pw_hash = hasher.hash("TestPass123!")
    with SessionLocal() as db:
        wh = Warehouse(code="WH-S1-MAIN", name="Bengaluru Main", location="Bengaluru")
        db.add(wh)
        db.flush()
        users = {
            role: User(
                username=f"{role}_user",
                password_hash=pw_hash,
                role=role,
                assigned_warehouse_id=wh.id if role in ("operator", "viewer") else None,
            )
            for role in ("admin", "operator", "driver", "distributor", "customer", "viewer")
        }
        driver2 = User(username="driver_two", password_hash=pw_hash, role="driver")
        db.add_all([*users.values(), driver2])
        db.commit()
        for u in [*users.values(), driver2]:
            db.refresh(u)

        s1 = Shipment(
            tracking_id="SCAI-DRV-101",
            product_name="Test Goods A",
            quantity=20,
            origin="Bengaluru Hub",
            destination="Mangaluru Customer",
            current_location="Bengaluru Hub",
            status="CREATED",
            origin_warehouse_id=wh.id,
            assigned_driver_id=users["driver"].id,
        )
        s2 = Shipment(
            tracking_id="SCAI-DRV-202",
            product_name="Test Goods B",
            quantity=15,
            origin="Mysuru Hub",
            destination="Hubballi",
            current_location="Mysuru Hub",
            status="CREATED",
            origin_warehouse_id=wh.id,
            assigned_driver_id=driver2.id,
        )
        db.add_all([s1, s2])
        db.commit()

    client = TestClient(app)
    try:
        yield client, SessionLocal, users, driver2
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _hdr(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user)}"}


def test_six_role_db_constraint_and_auth(rbac_env):
    client, SessionLocal, users, _ = rbac_env

    # All 6 roles authenticate and return expected role + permissions
    for role, user in users.items():
        res = client.post(
            "/api/auth/login",
            data={"username": user.username, "password": "TestPass123!"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["role"] == role
        me = client.get("/api/auth/me", headers=_hdr(user))
        assert me.status_code == 200
        assert me.json()["role"] == role
        assert isinstance(me.json()["permissions"], list)

    # Invalid role is rejected by ck_users_role check constraint
    with SessionLocal() as db:
        db.add(User(username="bad_role", password_hash="x", role="superuser"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_admin_operator_permission_separation(rbac_env):
    client, _, users, _ = rbac_env
    admin_hdr = _hdr(users["admin"])
    op_hdr = _hdr(users["operator"])

    # Operator cannot list/create/modify users
    assert client.get("/api/auth/users", headers=op_hdr).status_code == 403
    assert (
        client.post(
            "/api/auth/users",
            headers=op_hdr,
            json={"username": "new_drv", "password": "Password123!", "role": "driver"},
        ).status_code
        == 403
    )

    # Admin can list, create a driver, and change roles
    assert client.get("/api/auth/users", headers=admin_hdr).status_code == 200
    created = client.post(
        "/api/auth/users",
        headers=admin_hdr,
        json={"username": "new_drv", "password": "Password123!", "role": "driver"},
    )
    assert created.status_code == 201
    new_id = created.json()["id"]
    patched = client.patch(
        f"/api/auth/users/{new_id}/role",
        headers=admin_hdr,
        json={"role": "viewer"},
    )
    assert patched.status_code == 200
    assert patched.json()["role"] == "viewer"

    # Operator can list drivers for assignment
    drv_list = client.get("/api/auth/drivers", headers=op_hdr)
    assert drv_list.status_code == 200
    assert len(drv_list.json()) >= 2


def test_driver_assignment_and_isolation(rbac_env):
    client, _, users, driver2 = rbac_env
    op_hdr = _hdr(users["operator"])
    drv1_hdr = _hdr(users["driver"])
    viewer_hdr = _hdr(users["viewer"])

    # Driver 1 sees only SCAI-DRV-101
    listed = client.get("/api/shipments", headers=drv1_hdr)
    assert listed.status_code == 200
    ids = [s["tracking_id"] for s in listed.json()]
    assert ids == ["SCAI-DRV-101"]

    # Driver 1 cannot view, update, or access GPS of driver 2's shipment
    assert client.get("/api/shipments/SCAI-DRV-202", headers=drv1_hdr).status_code == 403
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-202/status",
            headers=drv1_hdr,
            json={"status": "DISPATCHED", "location": "Mysuru Hub"},
        ).status_code
        == 403
    )
    assert client.post("/api/shipments/SCAI-DRV-202/gps/start", headers=drv1_hdr).status_code == 403
    assert client.get("/api/shipments/SCAI-DRV-202/gps/history", headers=drv1_hdr).status_code == 403

    # Driver 1 CAN update status and share GPS on assigned shipment
    upd = client.patch(
        "/api/shipments/SCAI-DRV-101/status",
        headers=drv1_hdr,
        json={"status": "DISPATCHED", "location": "Bengaluru Hub", "remarks": "Loaded"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "DISPATCHED"

    gps_start = client.post("/api/shipments/SCAI-DRV-101/gps/start", headers=drv1_hdr)
    assert gps_start.status_code == 200
    assert gps_start.json()["gps_tracking_active"] is True

    gps_push = client.post(
        "/api/shipments/SCAI-DRV-101/gps",
        headers=drv1_hdr,
        json={"latitude": 12.9716, "longitude": 77.5946, "source": "BROWSER_GEOLOCATION"},
    )
    assert gps_push.status_code == 201

    # Reject assigning a non-driver user
    bad_assign = client.post(
        "/api/shipments/SCAI-DRV-101/assign-driver",
        headers=op_hdr,
        json={"driver_user_id": users["customer"].id},
    )
    assert bad_assign.status_code == 400

    # Operator reassigns SCAI-DRV-101 to driver2 -> driver1 loses access
    good_assign = client.post(
        "/api/shipments/SCAI-DRV-101/assign-driver",
        headers=op_hdr,
        json={"driver_user_id": driver2.id},
    )
    assert good_assign.status_code == 200
    assert good_assign.json()["assigned_driver_id"] == driver2.id
    assert client.get("/api/shipments/SCAI-DRV-101", headers=drv1_hdr).status_code == 403

    # Viewer is strictly read-only
    assert client.get("/api/shipments/SCAI-DRV-101", headers=viewer_hdr).status_code == 200
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-101/status",
            headers=viewer_hdr,
            json={"status": "IN_TRANSIT"},
        ).status_code
        == 403
    )


def test_driver_arrived_vs_reconciled_delivered(rbac_env):
    from sqlalchemy import select
    from app.models import Inventory, Product, Warehouse

    client, SessionLocal, users, driver2 = rbac_env
    op_hdr = _hdr(users["operator"])
    drv1_hdr = _hdr(users["driver"])
    drv2_hdr = _hdr(driver2)
    cust_hdr = _hdr(users["customer"])

    # Seed product + warehouse + inventory for manifest/receipt testing
    with SessionLocal() as db:
        wh = Warehouse(code="WH-BLR-S1", name="Bengaluru Hub", location="Bengaluru")
        prod = Product(sku="SKU-S1-100", name="Widget S1", category="General", unit_cost=10.0)
        db.add_all([wh, prod])
        db.flush()
        inv = Inventory(
            product_id=prod.id,
            warehouse_id=wh.id,
            on_hand_qty=100,
            reserved_qty=0,
            damaged_qty=0,
        )
        db.add(inv)
        shp = db.scalar(select(Shipment).where(Shipment.tracking_id == "SCAI-DRV-101"))
        assert shp is not None
        shp.quantity = 100
        db.commit()
        shp_id, prod_id, wh_id = shp.id, prod.id, wh.id

    # Operator creates dispatch manifest for SCAI-DRV-101 (loaded_qty=100)
    mf_r = client.post(
        "/api/reconciliation/manifests",
        headers=op_hdr,
        json={
            "shipment_id": shp_id,
            "product_id": prod_id,
            "warehouse_id": wh_id,
            "loaded_qty": 100,
            "expected_qty": 100,
            "idempotency_key": "mf-stage1-arrived",
        },
    )
    assert mf_r.status_code == 201
    manifest_id = mf_r.json()["id"]

    # Driver moves assigned shipment DISPATCHED -> IN_TRANSIT -> ARRIVED
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-101/status",
            headers=drv1_hdr,
            json={"status": "DISPATCHED", "location": "Bengaluru Hub"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-101/status",
            headers=drv1_hdr,
            json={"status": "IN_TRANSIT", "location": "Hassan Highway"},
        ).status_code
        == 200
    )
    arr = client.patch(
        "/api/shipments/SCAI-DRV-101/status",
        headers=drv1_hdr,
        json={"status": "ARRIVED", "location": "Mangaluru Hub"},
    )
    assert arr.status_code == 200
    assert arr.json()["status"] == "ARRIVED"

    # Driver 2 cannot mark unassigned shipment (SCAI-DRV-101) as ARRIVED
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-101/status",
            headers=drv2_hdr,
            json={"status": "ARRIVED", "location": "Mangaluru Hub"},
        ).status_code
        == 403
    )

    # Driver 1 cannot bypass goods receipt to mark shipment DELIVERED (403)
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-101/status",
            headers=drv1_hdr,
            json={"status": "DELIVERED", "location": "Mangaluru Hub"},
        ).status_code
        == 403
    )

    # Driver & Customer cannot record goods receipts (403)
    for bad_hdr in (drv1_hdr, cust_hdr):
        assert (
            client.post(
                "/api/reconciliation/receipts",
                headers=bad_hdr,
                json={
                    "manifest_id": manifest_id,
                    "good_received_qty": 100,
                    "damaged_received_qty": 0,
                    "idempotency_key": "rcpt-unauth",
                },
            ).status_code
            == 403
        )

    # Operator cannot mark DELIVERED before reconciliation is finalized (409)
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-101/status",
            headers=op_hdr,
            json={"status": "DELIVERED", "location": "Mangaluru Hub"},
        ).status_code
        == 409
    )

    # Authorised receiver/operator records partial receipt: 60 good, 10 damaged (30 still outstanding)
    rcpt1 = client.post(
        "/api/reconciliation/receipts",
        headers=op_hdr,
        json={
            "manifest_id": manifest_id,
            "good_received_qty": 60,
            "damaged_received_qty": 10,
            "receiving_warehouse_id": wh_id,
            "product_id": prod_id,
            "idempotency_key": "rcpt-stage1-p1",
        },
    )
    assert rcpt1.status_code == 201
    assert rcpt1.json()["reconciliation"]["investigation_status"] in {
        "PARTIALLY_RECEIVED",
        "PARTIAL_RECEIPT_OPEN",
        "DISCREPANCY_DETECTED",
    }
    assert rcpt1.json()["reconciliation"]["remaining_qty"] == 30

    # Still cannot mark DELIVERED while PARTIALLY_RECEIVED (409)
    assert (
        client.patch(
            "/api/shipments/SCAI-DRV-101/status",
            headers=op_hdr,
            json={"status": "DELIVERED", "location": "Mangaluru Hub"},
        ).status_code
        == 409
    )

    # Operator records final receipt (25 good, 5 missing via finalize_reconciliation=True)
    rcpt2 = client.post(
        "/api/reconciliation/receipts",
        headers=op_hdr,
        json={
            "manifest_id": manifest_id,
            "good_received_qty": 25,
            "damaged_received_qty": 0,
            "receiving_warehouse_id": wh_id,
            "product_id": prod_id,
            "finalize_reconciliation": True,
            "idempotency_key": "rcpt-stage1-p2",
        },
    )
    assert rcpt2.status_code == 201
    assert rcpt2.json()["reconciliation"]["investigation_status"] in {
        "DISCREPANCY_DETECTED",
        "FULLY_RECEIVED",
        "RESOLVED",
        "CLOSED",
    }
    assert rcpt2.json()["reconciliation"]["remaining_qty"] == 0
    assert rcpt2.json()["reconciliation"]["missing_qty"] == 5

    # Now operator can mark DELIVERED
    done = client.patch(
        "/api/shipments/SCAI-DRV-101/status",
        headers=op_hdr,
        json={"status": "DELIVERED", "location": "Mangaluru Hub"},
    )
    assert done.status_code == 200
    assert done.json()["status"] == "DELIVERED"
