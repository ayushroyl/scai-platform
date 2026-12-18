"""Stage 4 Tests: Impact Identification, Multi-Distributor Recovery, Approval Security & Concurrency."""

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
    BackupSourcingRequest,
    CustomerNotification,
    CustomerOrder,
    CustomerOrderItem,
    DistributorProductInventory,
    Inventory,
    PartnerDistributor,
    Product,
    Shipment,
    User,
    Warehouse,
)
from app.services.reservations import reserve_distributor_stock_atomic


@pytest.fixture()
def stage4_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "stage4_recovery.db"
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

    pw_hash = hasher.hash("TestPass123!")
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        wh1 = Warehouse(
            code="WH-S4-BLR",
            name="Bengaluru Hub",
            location="Bengaluru",
            latitude=12.9716,
            longitude=77.5946,
        )
        wh2 = Warehouse(
            code="WH-S4-HBL",
            name="Hubballi Hub",
            location="Hubballi",
            latitude=15.3647,
            longitude=75.1240,
        )
        db.add_all([wh1, wh2])
        db.flush()

        admin = User(username="s4_admin", password_hash=pw_hash, role="admin")
        op1 = User(
            username="s4_op1",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=wh1.id,
        )
        op2 = User(
            username="s4_op2",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=wh2.id,
        )
        drv1 = User(username="s4_drv1", password_hash=pw_hash, role="driver")
        cust1 = User(username="s4_cust1", password_hash=pw_hash, role="customer")
        dist_u1 = User(username="s4_dist1", password_hash=pw_hash, role="distributor")
        dist_u2 = User(username="s4_dist2", password_hash=pw_hash, role="distributor")
        viewer = User(
            username="s4_viewer",
            password_hash=pw_hash,
            role="viewer",
            assigned_warehouse_id=wh1.id,
        )
        db.add_all([admin, op1, op2, drv1, cust1, dist_u1, dist_u2, viewer])
        db.flush()

        prod = Product(
            sku="SKU-S4-100",
            name="Medical Kits",
            category="Healthcare",
            unit_cost=Decimal("25.00"),
        )
        db.add(prod)
        db.flush()

        # Unaffected wh2 has 30 units for Warehouse Transfer strategy
        db.add(
            Inventory(
                product_id=prod.id,
                warehouse_id=wh2.id,
                on_hand_qty=30,
                reserved_qty=0,
                damaged_qty=0,
                available_stock=30,
            )
        )

        dist1 = PartnerDistributor(
            distributor_code="DIST-S4-A",
            name="Hassan Partner A",
            location="Hassan",
            latitude=13.0033,
            longitude=76.1004,
            owner_user_id=dist_u1.id,
            partnership_status="ACTIVE",
            reliability_score=0.95,
            last_verified_at=now,
        )
        dist2 = PartnerDistributor(
            distributor_code="DIST-S4-B",
            name="Udupi Partner B",
            location="Udupi",
            latitude=13.3409,
            longitude=74.7421,
            owner_user_id=dist_u2.id,
            partnership_status="ACTIVE",
            reliability_score=0.90,
            last_verified_at=now,
        )
        dist_inactive = PartnerDistributor(
            distributor_code="DIST-S4-DEAD",
            name="Suspended Partner",
            location="Bengaluru",
            latitude=12.97,
            longitude=77.59,
            partnership_status="SUSPENDED",
            reliability_score=0.99,
            last_verified_at=now,
        )
        db.add_all([dist1, dist2, dist_inactive])
        db.flush()

        # Partner A: 80 physical - 10 reserved - 10 damaged = 60 available
        # Partner B: 40 physical - 0 reserved - 0 damaged = 40 available
        # Inactive: 500 available (must be excluded)
        db.add_all(
            [
                DistributorProductInventory(
                    distributor_id=dist1.id,
                    product_id=prod.id,
                    physical_stock=80,
                    reserved_stock=10,
                    damaged_stock=10,
                    unit_price=Decimal("30.00"),
                    lead_time_days=1,
                    last_verified_at=now,
                ),
                DistributorProductInventory(
                    distributor_id=dist2.id,
                    product_id=prod.id,
                    physical_stock=40,
                    reserved_stock=0,
                    damaged_stock=0,
                    unit_price=Decimal("32.00"),
                    lead_time_days=2,
                    last_verified_at=now,
                ),
                DistributorProductInventory(
                    distributor_id=dist_inactive.id,
                    product_id=prod.id,
                    physical_stock=500,
                    reserved_stock=0,
                    damaged_stock=0,
                    unit_price=Decimal("10.00"),
                    lead_time_days=1,
                    last_verified_at=now,
                ),
            ]
        )

        ord1 = CustomerOrder(
            order_number="ORD-S4-100",
            customer_user_id=cust1.id,
            customer_ref="s4_cust1",
            warehouse_id=wh1.id,
            status="CONFIRMED",
            original_eta=now + timedelta(days=2),
            delivery_address="Mangaluru Hospital Road",
            delivery_lat=12.9141,
            delivery_lng=74.8560,
        )
        db.add(ord1)
        db.flush()
        db.add(
            CustomerOrderItem(
                order_id=ord1.id,
                product_id=prod.id,
                ordered_qty=100,
                allocated_qty=100,
                shortage_qty=0,
                unit_price=Decimal("25.00"),
            )
        )

        s1 = Shipment(
            tracking_id="SCAI-S4-100",
            product_name="Medical Kits",
            quantity=100,
            origin="Bengaluru",
            destination="Mangaluru Hospital Road",
            current_location="Sakleshpur",
            origin_lat=12.9716,
            origin_lng=77.5946,
            destination_lat=12.9141,
            destination_lng=74.8560,
            status="IN_TRANSIT",
            origin_warehouse_id=wh1.id,
            assigned_driver_id=drv1.id,
            order_id=ord1.id,
        )
        db.add(s1)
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
                "drv1": drv1,
                "cust1": cust1,
                "dist_u1": dist_u1,
                "dist_u2": dist_u2,
                "viewer": viewer,
                "prod": prod,
                "s1": s1,
                "ord1": ord1,
                "dist1": dist1,
                "dist2": dist2,
            },
        )
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _hdr(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user)}"}


def test_stage4_impact_multi_distributor_approval_and_execution(stage4_env):
    client, SessionLocal, ctx = stage4_env
    drv1_h = _hdr(ctx["drv1"])
    op1_h = _hdr(ctx["op1"])
    op2_h = _hdr(ctx["op2"])

    # 1. Driver reports landslide destroying all 100 units
    rep = client.post(
        "/api/disruptions/report",
        headers=drv1_h,
        json={
            "shipment_id": ctx["s1"].id,
            "category": "LANDSLIDE",
            "severity_level": "CRITICAL",
            "title": "Shiradi Ghat Road Blocked",
            "description": "Cargo damaged in landslide; truck cannot continue.",
            "affected_location": "Sakleshpur",
            "latitude": 12.9442,
            "longitude": 75.7866,
            "location_status": "GPS",
            "cargo_affected": True,
            "can_continue": False,
            "reported_affected_qty": 100,
            "idempotency_key": "s4-inc-1",
        },
    )
    assert rep.status_code == 201
    inc_id = rep.json()["id"]

    # 2. Impact analysis identifies shipment, order, product, quantity, and $2500 financial exposure
    imp_r = client.post(f"/api/disruptions/incidents/{inc_id}/impact", headers=op1_h)
    assert imp_r.status_code == 200
    imp = imp_r.json()
    assert imp["total_affected_qty"] == 100
    assert imp["estimated_financial_exposure"] == 2500.0
    assert imp["recovery_urgency"] == "CRITICAL"
    assert len(imp["affected_orders"]) == 1
    assert imp["affected_orders"][0]["order_number"] == "ORD-S4-100"

    # Wrong-warehouse operator blocked (403)
    assert client.post(f"/api/disruptions/incidents/{inc_id}/impact", headers=op2_h).status_code == 403

    # 3. Generate recovery plans: includes multi-distributor split (60 + 40 = 100), warehouse transfer, replenishment, reroute, wait
    plans_r = client.post(
        f"/api/disruptions/incidents/{inc_id}/recovery-plans",
        headers=op1_h,
        json={"product_id": ctx["prod"].id, "required_qty": 100},
    )
    assert plans_r.status_code == 201
    plans = plans_r.json()
    strategies = {p["strategy_type"]: p for p in plans}
    assert "BACKUP_DISTRIBUTOR_PARTIAL" in strategies or "BACKUP_DISTRIBUTOR_FULL" in strategies
    assert "WAREHOUSE_TRANSFER" in strategies
    assert "SUPPLIER_REPLENISHMENT" in strategies
    assert "WAIT_MONITOR" in strategies

    backup_plan = strategies.get("BACKUP_DISTRIBUTOR_PARTIAL") or strategies["BACKUP_DISTRIBUTOR_FULL"]
    assert backup_plan["replacement_qty"] == 100
    assert backup_plan["remaining_shortage_qty"] == 0
    assert len(backup_plan["allocations"]) == 2
    assert sorted(a["recommended_fulfill_qty"] for a in backup_plan["allocations"]) == [40, 60]
    assert backup_plan["explanation"]["requires_human_approval"] is True

    # 4. Non-operator/non-admin roles & wrong-warehouse operator CANNOT approve (403)
    for role_key in ("drv1", "cust1", "dist_u1", "viewer", "op2"):
        assert (
            client.post(
                f"/api/recovery/plans/{backup_plan['id']}/approve",
                headers=_hdr(ctx[role_key]),
                json={"reason": "Unauthorized"},
            ).status_code
            == 403
        )

    # 5. Scoped operator approves with reason; duplicate approval rejected (409)
    app_r = client.post(
        f"/api/recovery/plans/{backup_plan['id']}/approve",
        headers=op1_h,
        json={"reason": "Approved 60+40 split across Hassan & Udupi partners"},
    )
    assert app_r.status_code == 200
    assert app_r.json()["approval_status"] == "APPROVED"
    assert (
        client.post(
            f"/api/recovery/plans/{backup_plan['id']}/approve",
            headers=op1_h,
        ).status_code
        == 409
    )

    # 6. Execute approved plan: reserves 60 + 40 atomically, creates 2 BackupSourcingRequests + 2 replacement shipments
    exec_r = client.post(
        f"/api/recovery/plans/{backup_plan['id']}/execute",
        headers=op1_h,
        json={"idempotency_key": "s4-exec-1"},
    )
    assert exec_r.status_code == 200
    assert exec_r.json()["status"] == "COMPLETED"
    assert exec_r.json()["recovered_qty"] == 100

    # Duplicate execution is idempotent
    exec_dup = client.post(
        f"/api/recovery/plans/{backup_plan['id']}/execute",
        headers=op1_h,
        json={"idempotency_key": "s4-exec-1"},
    )
    assert exec_dup.status_code == 200
    assert exec_dup.json()["id"] == exec_r.json()["id"]

    with SessionLocal() as db:
        rep_ships = db.scalars(
            select(Shipment).where(Shipment.is_replacement == True)  # noqa: E712
        ).all()
        assert len(rep_ships) == 2
        assert sorted(s.quantity for s in rep_ships) == [40, 60]

        reqs = db.scalars(select(BackupSourcingRequest)).all()
        assert len(reqs) == 2

        d1_notifs = db.scalars(
            select(CustomerNotification).where(
                CustomerNotification.recipient_user_id == ctx["dist_u1"].id
            )
        ).all()
        assert len(d1_notifs) >= 1


def test_stage4_concurrent_distributor_reservation_never_oversells(stage4_env):
    _, SessionLocal, ctx = stage4_env

    # Set Partner A stock to 100 physical, 0 reserved, 0 damaged
    with SessionLocal() as db:
        inv = db.scalar(
            select(DistributorProductInventory).where(
                DistributorProductInventory.distributor_id == ctx["dist1"].id,
                DistributorProductInventory.product_id == ctx["prod"].id,
            )
        )
        assert inv is not None
        inv.physical_stock = 100
        inv.reserved_stock = 0
        inv.damaged_stock = 0
        inv_id = inv.id
        db.commit()

    def _try_reserve(qty: int, key: str) -> bool:
        with SessionLocal() as db:
            try:
                reserve_distributor_stock_atomic(
                    db,
                    distributor_inventory_id=inv_id,
                    quantity=qty,
                    idempotency_key=key,
                )
                return True
            except ValueError:
                db.rollback()
                return False

    # Competing 80 and 50 unit reservations against 100 available -> at most 1 succeeds
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_try_reserve, 80, "conc-s4-80")
        f2 = pool.submit(_try_reserve, 50, "conc-s4-50")
        outcomes = [f1.result(), f2.result()]

    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 1

    with SessionLocal() as db:
        inv_after = db.get(DistributorProductInventory, inv_id)
        assert inv_after is not None
        assert inv_after.reserved_stock in (50, 80)
        assert inv_after.reserved_stock <= 100


def test_stage4_multi_distributor_partial_failure_rolls_back_completely(stage4_env):
    from app.models import RecoveryExecutionRecord

    client, SessionLocal, ctx = stage4_env
    drv1_h = _hdr(ctx["drv1"])
    op1_h = _hdr(ctx["op1"])

    rep = client.post(
        "/api/disruptions/report",
        headers=drv1_h,
        json={
            "shipment_id": ctx["s1"].id,
            "category": "LANDSLIDE",
            "severity_level": "CRITICAL",
            "title": "Rollback Test Landslide",
            "description": "Cargo damaged; testing multi-distributor atomic rollback.",
            "cargo_affected": True,
            "can_continue": False,
            "reported_affected_qty": 100,
            "idempotency_key": "s4-inc-rollback",
        },
    )
    assert rep.status_code == 201
    inc_id = rep.json()["id"]

    plans_r = client.post(
        f"/api/disruptions/incidents/{inc_id}/recovery-plans",
        headers=op1_h,
        json={"product_id": ctx["prod"].id, "required_qty": 100},
    )
    assert plans_r.status_code == 201
    backup_plan = next(
        p for p in plans_r.json() if p["strategy_type"].startswith("BACKUP_DISTRIBUTOR")
    )
    assert len(backup_plan["allocations"]) == 2
    assert client.post(
        f"/api/recovery/plans/{backup_plan['id']}/approve", headers=op1_h
    ).status_code == 200

    # Deplete second distributor's stock before execution so step 2 fails
    with SessionLocal() as db:
        inv2 = db.scalar(
            select(DistributorProductInventory).where(
                DistributorProductInventory.distributor_id == ctx["dist2"].id,
                DistributorProductInventory.product_id == ctx["prod"].id,
            )
        )
        assert inv2 is not None
        inv2.physical_stock = 0
        db.commit()

    exec_r = client.post(
        f"/api/recovery/plans/{backup_plan['id']}/execute",
        headers=op1_h,
        json={"idempotency_key": "s4-exec-rollback"},
    )
    assert exec_r.status_code == 409

    # Verify complete rollback: Partner A reserved_stock unchanged (10), zero sourcing reqs, zero replacement shipments, no updated_eta, no execution record
    with SessionLocal() as db:
        inv1 = db.scalar(
            select(DistributorProductInventory).where(
                DistributorProductInventory.distributor_id == ctx["dist1"].id,
                DistributorProductInventory.product_id == ctx["prod"].id,
            )
        )
        assert inv1 is not None
        assert inv1.reserved_stock == 10
        assert db.scalars(select(BackupSourcingRequest)).all() == []
        assert db.scalars(select(Shipment).where(Shipment.is_replacement == True)).all() == []  # noqa: E712
        assert db.scalars(select(RecoveryExecutionRecord)).all() == []
        ord_after = db.get(CustomerOrder, ctx["ord1"].id)
        assert ord_after is not None
        assert ord_after.updated_eta is None


def test_stage4_simultaneous_duplicate_execution_and_distributor_portal_workflow(stage4_env):
    from app.models import RecoveryExecutionRecord

    client, SessionLocal, ctx = stage4_env
    drv1_h = _hdr(ctx["drv1"])
    op1_h = _hdr(ctx["op1"])
    d1_h = _hdr(ctx["dist_u1"])
    d2_h = _hdr(ctx["dist_u2"])

    rep = client.post(
        "/api/disruptions/report",
        headers=drv1_h,
        json={
            "shipment_id": ctx["s1"].id,
            "category": "FLOOD",
            "severity_level": "HIGH",
            "title": "Duplicate Execution Test",
            "description": "Testing simultaneous duplicate plan execution protection.",
            "cargo_affected": True,
            "can_continue": False,
            "reported_affected_qty": 100,
            "idempotency_key": "s4-inc-dupexec",
        },
    )
    assert rep.status_code == 201
    inc_id = rep.json()["id"]
    plans_r = client.post(
        f"/api/disruptions/incidents/{inc_id}/recovery-plans",
        headers=op1_h,
        json={"product_id": ctx["prod"].id, "required_qty": 100},
    )
    backup_plan = next(
        p for p in plans_r.json() if p["strategy_type"].startswith("BACKUP_DISTRIBUTOR")
    )
    plan_id = backup_plan["id"]
    assert client.post(f"/api/recovery/plans/{plan_id}/approve", headers=op1_h).status_code == 200

    def _call_execute(key: str) -> int:
        return client.post(
            f"/api/recovery/plans/{plan_id}/execute",
            headers=op1_h,
            json={"idempotency_key": key},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_call_execute, "dup-key-A")
        f2 = pool.submit(_call_execute, "dup-key-B")
        codes = [f1.result(), f2.result()]

    assert 200 in codes
    with SessionLocal() as db:
        execs = db.scalars(
            select(RecoveryExecutionRecord).where(
                RecoveryExecutionRecord.plan_option_id == plan_id
            )
        ).all()
        assert len(execs) == 1
        assert len(db.scalars(select(Shipment).where(Shipment.is_replacement == True)).all()) == 2  # noqa: E712

    # Distributor Portal workflow: operator creates a PENDING_APPROVAL sourcing request for Partner A
    with SessionLocal() as db:
        inv1 = db.scalar(
            select(DistributorProductInventory).where(
                DistributorProductInventory.distributor_id == ctx["dist1"].id,
                DistributorProductInventory.product_id == ctx["prod"].id,
            )
        )
        assert inv1 is not None
        inv1.physical_stock += 50
        inv1_id = inv1.id
        db.commit()

    req_r = client.post(
        "/api/sourcing-requests",
        headers=op1_h,
        json={
            "order_id": ctx["ord1"].id,
            "distributor_inventory_id": inv1_id,
            "requested_qty": 20,
            "idempotency_key": "dp-portal-req-1",
        },
    )
    assert req_r.status_code == 201
    req_id = req_r.json()["id"]
    assert client.post(f"/api/sourcing-requests/{req_id}/approve", headers=op1_h).status_code == 200

    # Distributor 1 sees it, Distributor 2 cannot accept/reject it (403)
    d1_reqs = client.get("/api/distributor/me/sourcing-requests", headers=d1_h).json()
    assert any(r["id"] == req_id for r in d1_reqs)
    assert (
        client.post(
            f"/api/distributor/me/sourcing-requests/{req_id}/accept",
            headers=d2_h,
            json={"accepted_qty": 10},
        ).status_code
        == 403
    )

    # Distributor 1 confirms partial fulfilment (15 of 20)
    acc = client.post(
        f"/api/distributor/me/sourcing-requests/{req_id}/accept",
        headers=d1_h,
        json={"accepted_qty": 15},
    )
    assert acc.status_code == 200
    assert acc.json()["allocated_qty"] == 15
    assert acc.json()["status"] == "RESERVED"
