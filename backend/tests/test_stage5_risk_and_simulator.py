"""Stage 5 Tests: Predictive Risk Intelligence, 6 What-If Scenarios, RBAC & Operational Isolation."""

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
    CustomerOrder,
    DistributorProductInventory,
    Inventory,
    InventoryReservation,
    ModelRegistry,
    PartnerDistributor,
    Product,
    PurchaseOrder,
    RecoveryExecutionRecord,
    Shipment,
    User,
    Warehouse,
)


@pytest.fixture()
def stage5_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "stage5_risk_sim.db"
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
            code="WH-S5-BLR",
            name="Bengaluru Hub",
            location="Bengaluru",
            latitude=12.9716,
            longitude=77.5946,
        )
        db.add(wh1)
        db.flush()

        admin = User(username="s5_admin", password_hash=pw_hash, role="admin")
        op1 = User(
            username="s5_op1",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=wh1.id,
        )
        op_null = User(
            username="s5_op_null",
            password_hash=pw_hash,
            role="operator",
            assigned_warehouse_id=None,
        )
        viewer = User(
            username="s5_viewer",
            password_hash=pw_hash,
            role="viewer",
            assigned_warehouse_id=wh1.id,
        )
        cust = User(username="s5_cust", password_hash=pw_hash, role="customer")
        drv = User(username="s5_drv", password_hash=pw_hash, role="driver")
        db.add_all([admin, op1, op_null, viewer, cust, drv])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Rice Bags", category="Foods", unit_cost=Decimal("20.00"))
        db.add(prod)
        db.flush()

        db.add(
            Inventory(
                product_id=prod.id,
                warehouse_id=wh1.id,
                on_hand_qty=50,
                reserved_qty=10,
                damaged_qty=5,
                available_stock=35,
                safety_stock=40,
                lead_time_days=4,
            )
        )
        db.add(
            PurchaseOrder(
                po_number="PO-S5-1",
                product_id=prod.id,
                warehouse_id=wh1.id,
                supplier_ref="Supplier X",
                ordered_qty=60,
                received_qty=0,
                unit_cost=Decimal("18.00"),
                status="ORDERED",
            )
        )

        dist1 = PartnerDistributor(
            distributor_code="DIST-S5-1",
            name="Coastal Backup",
            location="Mangaluru",
            latitude=12.9141,
            longitude=74.8560,
            partnership_status="ACTIVE",
            reliability_score=0.92,
            last_verified_at=now,
        )
        db.add(dist1)
        db.flush()
        db.add(
            DistributorProductInventory(
                distributor_id=dist1.id,
                product_id=prod.id,
                physical_stock=100,
                reserved_stock=0,
                damaged_stock=0,
                unit_price=Decimal("22.00"),
                lead_time_days=2,
                last_verified_at=now,
            )
        )

        ord1 = CustomerOrder(
            order_number="ORD-S5-1",
            customer_user_id=cust.id,
            customer_ref="s5_cust",
            warehouse_id=wh1.id,
            status="CONFIRMED",
        )
        db.add(ord1)
        db.flush()

        s1 = Shipment(
            tracking_id="SCAI-S5-1",
            product_name="Rice Bags",
            quantity=30,
            origin="Bengaluru",
            destination="Mangaluru",
            current_location="Hassan",
            origin_lat=12.9716,
            origin_lng=77.5946,
            destination_lat=12.9141,
            destination_lng=74.8560,
            status="DELAYED",
            expected_delivery=now + timedelta(hours=6),
            origin_warehouse_id=wh1.id,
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
                "op_null": op_null,
                "viewer": viewer,
                "cust": cust,
                "drv": drv,
                "prod": prod,
                "wh1": wh1,
                "dist1": dist1,
                "s1": s1,
            },
        )
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _hdr(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user)}"}


def test_stage5_predictive_risk_intelligence_and_rbac(stage5_env):
    client, _, ctx = stage5_env
    op1_h = _hdr(ctx["op1"])
    op_null_h = _hdr(ctx["op_null"])
    viewer_h = _hdr(ctx["viewer"])
    cust_h = _hdr(ctx["cust"])

    # Unassigned operator, customer denied (403)
    assert client.get("/api/risk/overview", headers=op_null_h).status_code == 403
    assert client.get("/api/risk/overview", headers=cust_h).status_code == 403

    # Scoped operator & viewer succeed
    assert client.get("/api/risk/overview", headers=viewer_h).status_code == 200
    ov = client.get("/api/risk/overview", headers=op1_h).json()
    assert ov["summary"]["high_risk_shipments"] >= 1
    assert ov["summary"]["stockout_warnings"] >= 1
    assert ov["summary"]["distributors_low_data"] == 1

    # Shipment risk uses trained DataCo model and records model_version
    sh_risk = ov["shipments"][0]
    assert sh_risk["entity_id"] == "SCAI-S5-1"
    assert sh_risk["risk_category"] in {"HIGH", "CRITICAL"}
    assert sh_risk["model_version"] != "unavailable"

    # Inventory excludes unreceived PO from physical availability (50 - 10 - 5 = 35 <= 40 safety_stock)
    inv_risk = ov["inventory"][0]
    assert inv_risk["available_stock"] == 35
    assert inv_risk["incoming_po_qty"] == 60
    assert inv_risk["alert_type"] == "HIGH_STOCKOUT_RISK"

    # Distributor with < 2 historical requests labelled LOW DATA / INSUFFICIENT EVIDENCE
    dist_risk = ov["distributors"][0]
    assert dist_risk["risk_category"] == "LOW DATA / INSUFFICIENT EVIDENCE"


def test_stage5_what_if_scenarios_comparison_and_strict_isolation(stage5_env):
    client, SessionLocal, ctx = stage5_env
    op1_h = _hdr(ctx["op1"])
    viewer_h = _hdr(ctx["viewer"])
    cust_h = _hdr(ctx["cust"])
    drv_h = _hdr(ctx["drv"])

    # Snapshot operational state BEFORE simulations
    def _snapshot():
        with SessionLocal() as db:
            inv = db.scalars(select(Inventory)).all()
            dinv = db.scalars(select(DistributorProductInventory)).all()
            return {
                "inv": [(i.on_hand_qty, i.reserved_qty, i.damaged_qty, i.available_stock) for i in inv],
                "dinv": [(d.physical_stock, d.reserved_stock, d.damaged_stock) for d in dinv],
                "orders": len(db.scalars(select(CustomerOrder)).all()),
                "shipments": [(s.status, s.quantity) for s in db.scalars(select(Shipment)).all()],
                "reservations": len(db.scalars(select(InventoryReservation)).all()),
                "pos": len(db.scalars(select(PurchaseOrder)).all()),
                "bsr": len(db.scalars(select(BackupSourcingRequest)).all()),
                "execs": len(db.scalars(select(RecoveryExecutionRecord)).all()),
                "models": len(db.scalars(select(ModelRegistry)).all()),
            }

    before = _snapshot()

    # Viewer, customer, driver cannot create/run simulations (403)
    for bad_h in (viewer_h, cust_h, drv_h):
        assert (
            client.post(
                "/api/simulations",
                headers=bad_h,
                json={"scenario_type": "DEMAND_SPIKE", "title": "Blocked", "params": {}},
            ).status_code
            == 403
        )

    # Contradictory COMBINED input rejected (422)
    assert (
        client.post(
            "/api/simulations",
            headers=op1_h,
            json={
                "scenario_type": "COMBINED",
                "title": "Bad Combo",
                "params": {
                    "scenarios": [
                        {"scenario_type": "DEMAND_SPIKE", "params": {}},
                        {"scenario_type": "DEMAND_SPIKE", "params": {}},
                    ]
                },
            },
        ).status_code
        == 422
    )

    # Run all 6 scenario types
    scenarios = [
        (
            "TRANSPORTATION_CALAMITY",
            "Flood on NH-75",
            {"shipment_id": ctx["s1"].id, "product_id": ctx["prod"].id, "delay_hours": 48, "affected_pct": 100},
        ),
        (
            "DISTRIBUTOR_FAILURE",
            "Coastal Partner Offline",
            {"distributor_id": ctx["dist1"].id, "product_id": ctx["prod"].id, "required_qty": 50},
        ),
        (
            "DEMAND_SPIKE",
            "+30% Demand Spike",
            {"product_id": ctx["prod"].id, "demand_increase_pct": 30, "horizon_days": 14, "baseline_daily_demand": 5},
        ),
        (
            "WAREHOUSE_LOSS",
            "40 Unit Warehouse Loss",
            {"product_id": ctx["prod"].id, "lost_qty": 40},
        ),
        (
            "SUPPLIER_DELAY",
            "+5d Supplier Delay",
            {"additional_lead_time_days": 5},
        ),
        (
            "COMBINED",
            "Flood + Demand Spike",
            {
                "scenarios": [
                    {"scenario_type": "TRANSPORTATION_CALAMITY", "params": {"delay_hours": 36, "affected_qty": 30}},
                    {"scenario_type": "DEMAND_SPIKE", "params": {"demand_increase_pct": 40, "horizon_days": 7}},
                ]
            },
        ),
    ]

    sim_ids: list[int] = []
    for stype, title, params in scenarios:
        res = client.post(
            "/api/simulations",
            headers=op1_h,
            json={"scenario_type": stype, "title": title, "params": params},
        )
        assert res.status_code == 201
        body = res.json()
        assert body["is_simulated"] is True
        assert body["engine_version"] == "scai-sim-v1.0"
        sim_ids.append(body["id"])

    # Simultaneous simulation requests do not interfere
    def _run_concurrent(idx: int) -> int:
        return client.post(
            "/api/simulations",
            headers=op1_h,
            json={
                "scenario_type": "SUPPLIER_DELAY",
                "title": f"Concurrent Sim {idx}",
                "params": {"additional_lead_time_days": idx + 1},
            },
        ).status_code

    with ThreadPoolExecutor(max_workers=3) as pool:
        assert all(code == 201 for code in pool.map(_run_concurrent, range(3)))

    # Side-by-side comparison works & viewer can read simulations
    cmp_r = client.post(
        "/api/simulations/compare",
        headers=viewer_h,
        json={"simulation_ids": sim_ids[:3]},
    )
    assert cmp_r.status_code == 200
    assert cmp_r.json()["count"] == 3

    # Operational database state is 100% UNCHANGED after all simulations
    assert _snapshot() == before
