"""Tests for Live GPS Tracking, Customer Delivery Location, Ownership RBAC, and Replacement Shipments."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
    DistributorProductInventory,
    Inventory,
    PartnerDistributor,
    Product,
    Shipment,
    ShipmentEvent,
    User,
    Warehouse,
)
from app.models.inventory import utcnow


@pytest.fixture()
def tracking_env(tmp_path: Path):
    db_path = tmp_path / "phase13_tracking.db"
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
        op = User(username="op13@scai.ai", password_hash=pw, role="operator")
        cust1 = User(username="cust13a@scai.ai", password_hash=pw, role="customer")
        cust2 = User(username="cust13b@scai.ai", password_hash=pw, role="customer")
        dist_u1 = User(username="dist13a@scai.ai", password_hash=pw, role="distributor")
        dist_u2 = User(username="dist13b@scai.ai", password_hash=pw, role="distributor")
        viewer = User(username="view13@scai.ai", password_hash=pw, role="viewer")
        db.add_all([op, cust1, cust2, dist_u1, dist_u2, viewer])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Widget P13", unit_cost=Decimal("10.00"))
        wh = Warehouse(
            code="WH-BLR-13",
            name="Bengaluru Hub",
            location="Bengaluru, Karnataka",
            latitude=12.9716,
            longitude=77.5946,
        )
        db.add_all([prod, wh])
        db.flush()
        op.assigned_warehouse_id = wh.id
        viewer.assigned_warehouse_id = wh.id

        db.add(
            Inventory(
                product_id=prod.id,
                warehouse_id=wh.id,
                on_hand_qty=100,
                reserved_qty=0,
                damaged_qty=0,
                available_stock=100,
            )
        )

        dist1 = PartnerDistributor(
            distributor_code="DIST-13-A",
            name="Partner A",
            location="Mysuru, Karnataka",
            latitude=12.2958,
            longitude=76.6394,
            owner_user_id=dist_u1.id,
            partnership_status="ACTIVE",
            reliability_score=0.95,
            last_verified_at=utcnow(),
        )
        dist2 = PartnerDistributor(
            distributor_code="DIST-13-B",
            name="Partner B",
            location="Hubballi, Karnataka",
            latitude=15.3647,
            longitude=75.1240,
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
            physical_stock=60,
            reserved_stock=0,
            damaged_stock=0,
            available_stock=60,
            unit_price=Decimal("11.00"),
            lead_time_days=1,
            last_verified_at=utcnow(),
        )
        d_inv2 = DistributorProductInventory(
            distributor_id=dist2.id,
            product_id=prod.id,
            physical_stock=40,
            reserved_stock=0,
            damaged_stock=0,
            available_stock=40,
            unit_price=Decimal("12.00"),
            lead_time_days=2,
            last_verified_at=utcnow(),
        )
        db.add_all([d_inv1, d_inv2])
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
            "prod_id": prod.id,
            "wh_id": wh.id,
            "dist1_id": dist1.id,
            "dist2_id": dist2.id,
            "d_inv1_id": d_inv1.id,
            "d_inv2_id": d_inv2.id,
        }

    client = TestClient(app)
    yield client, SessionLocal, tokens, ids
    app.dependency_overrides.clear()
    engine.dispose()


def test_delivery_location_real_gps_and_rbac_isolation(tracking_env):
    """Customer delivery coords, operator location updates, real GPS validation, and cross-account isolation."""
    client, SessionLocal, tokens, ids = tracking_env
    op_h = {"Authorization": f"Bearer {tokens['op']}"}
    c1_h = {"Authorization": f"Bearer {tokens['cust1']}"}
    c2_h = {"Authorization": f"Bearer {tokens['cust2']}"}
    v_h = {"Authorization": f"Bearer {tokens['viewer']}"}

    # Customer places order with Mangaluru delivery coordinates
    ord_r = client.post(
        "/api/orders",
        headers=c1_h,
        json={
            "warehouse_id": ids["wh_id"],
            "idempotency_key": "ord-13-loc",
            "items": [{"product_id": ids["prod_id"], "quantity": 10}],
            "delivery_address": "Mangaluru Port Road, Karnataka",
            "delivery_lat": 12.9141,
            "delivery_lng": 74.8560,
            "delivery_location_source": "CUSTOMER_SELECTED_HUB",
        },
    )
    assert ord_r.status_code == 201
    order_id = ord_r.json()["id"]
    assert ord_r.json()["delivery_lat"] == 12.9141

    # Customer can update delivery location before dispatch; Customer 2 blocked (403)
    assert (
        client.patch(
            f"/api/orders/{order_id}/delivery-location",
            headers=c2_h,
            json={"delivery_address": "Hacked", "delivery_lat": 12.0, "delivery_lng": 75.0},
        ).status_code
        == 403
    )

    # Operator creates shipment linked to warehouse & order (inherits verified coords)
    shp_r = client.post(
        "/api/shipments",
        headers=op_h,
        json={
            "product_name": "Widget P13",
            "quantity": 10,
            "origin": "Bengaluru, Karnataka",
            "destination": "Mangaluru Port Road, Karnataka",
            "origin_warehouse_id": ids["wh_id"],
            "order_id": order_id,
        },
    )
    assert shp_r.status_code == 201
    tid = shp_r.json()["tracking_id"]
    assert shp_r.json()["is_coordinates_verified"] is True

    # Customer 1 can track; Customer 2 gets 403 and sees 0 shipments
    assert client.get(f"/api/shipments/{tid}", headers=c1_h).status_code == 200
    assert client.get(f"/api/shipments/{tid}", headers=c2_h).status_code == 403
    assert client.get("/api/shipments", headers=c2_h).json() == []

    # Viewer cannot mutate locations or GPS
    assert (
        client.post(f"/api/shipments/{tid}/gps/start", headers=v_h).status_code == 403
    )

    # GPS update rejected when tracking not started (409)
    now_iso = datetime.now(timezone.utc).isoformat()
    assert (
        client.post(
            f"/api/shipments/{tid}/gps",
            headers=op_h,
            json={"latitude": 12.95, "longitude": 76.1, "recorded_at": now_iso},
        ).status_code
        == 409
    )

    # Start real GPS -> reject stale (>15 min) & invalid coords -> accept valid GPS -> stop GPS
    assert client.post(f"/api/shipments/{tid}/gps/start", headers=op_h).status_code == 200
    stale_iso = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    assert (
        client.post(
            f"/api/shipments/{tid}/gps",
            headers=op_h,
            json={"latitude": 12.95, "longitude": 76.1, "recorded_at": stale_iso},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/shipments/{tid}/gps",
            headers=op_h,
            json={"latitude": 120.0, "longitude": 76.1, "recorded_at": now_iso},
        ).status_code
        == 422
    )
    gps_ok = client.post(
        f"/api/shipments/{tid}/gps",
        headers=op_h,
        json={"latitude": 12.945, "longitude": 76.25, "recorded_at": now_iso},
    )
    assert gps_ok.status_code == 201
    hist = client.get(f"/api/shipments/{tid}/gps/history", headers=c1_h)
    assert hist.status_code == 200 and len(hist.json()) == 1
    assert client.post(f"/api/shipments/{tid}/gps/stop", headers=op_h).status_code == 200


def test_calamity_recovery_creates_replacement_shipment_and_concurrent_sourcing(tracking_env):
    """Calamity execution creates linked replacement shipment without overwriting original + concurrent distributor safety."""
    client, SessionLocal, tokens, ids = tracking_env
    op_h = {"Authorization": f"Bearer {tokens['op']}"}
    c1_h = {"Authorization": f"Bearer {tokens['cust1']}"}
    d1_h = {"Authorization": f"Bearer {tokens['dist1']}"}
    d2_h = {"Authorization": f"Bearer {tokens['dist2']}"}

    ord_r = client.post(
        "/api/orders",
        headers=c1_h,
        json={
            "warehouse_id": ids["wh_id"],
            "idempotency_key": "ord-13-calamity",
            "items": [{"product_id": ids["prod_id"], "quantity": 100}],
            "delivery_address": "Mangaluru, Karnataka",
            "delivery_lat": 12.9141,
            "delivery_lng": 74.8560,
        },
    )
    assert ord_r.status_code == 201
    order_id = ord_r.json()["id"]

    shp_r = client.post(
        "/api/shipments",
        headers=op_h,
        json={
            "product_name": "Widget P13",
            "quantity": 100,
            "origin": "Bengaluru, Karnataka",
            "destination": "Mangaluru, Karnataka",
            "origin_warehouse_id": ids["wh_id"],
            "order_id": order_id,
        },
    )
    assert shp_r.status_code == 201
    orig_ship_id = shp_r.json()["id"]
    orig_tid = shp_r.json()["tracking_id"]

    # Report -> Verify -> Impact -> Recovery Plans -> Approve -> Execute
    inc_r = client.post(
        "/api/disruptions/incidents",
        headers=op_h,
        json={
            "disruption_type": "Landslide",
            "title": "Shiradi Ghat Landslide",
            "severity_level": "CRITICAL",
            "shipment_id": orig_ship_id,
            "order_id": order_id,
            "reported_affected_qty": 100,
            "idempotency_key": "disr-13-landslide",
        },
    )
    assert inc_r.status_code == 201
    disr_id = inc_r.json()["id"]
    assert (
        client.post(
            f"/api/disruptions/incidents/{disr_id}/verify",
            headers=op_h,
            json={"confirmed_damage_qty": 100, "confirmed_missing_qty": 0},
        ).status_code
        == 200
    )
    assert client.post(f"/api/disruptions/incidents/{disr_id}/impact", headers=op_h).status_code == 200
    plans_r = client.post(
        f"/api/disruptions/incidents/{disr_id}/recovery-plans",
        headers=op_h,
        json={"product_id": ids["prod_id"], "required_qty": 100},
    )
    assert plans_r.status_code == 201
    backup_plans = [p for p in plans_r.json() if p["strategy_type"].startswith("BACKUP_DISTRIBUTOR")]
    assert len(backup_plans) >= 1
    plan_id = backup_plans[0]["id"]

    assert client.post(f"/api/recovery/plans/{plan_id}/approve", headers=op_h).status_code == 200
    exec_r = client.post(
        f"/api/recovery/plans/{plan_id}/execute",
        headers=op_h,
        json={"idempotency_key": "exec-13-rep"},
    )
    assert exec_r.status_code == 200

    # Replacement shipment(s) created & linked; original shipment history preserved
    cust_ships = client.get("/api/shipments", headers=c1_h).json()
    rep_ships = [s for s in cust_ships if s["is_replacement"]]
    assert len(rep_ships) == 2
    for rep in rep_ships:
        assert rep["parent_shipment_id"] == orig_ship_id
        assert rep["disruption_id"] == disr_id
        assert rep["recovery_plan_id"] == plan_id
        assert rep["tracking_id"] != orig_tid

    # Assigned distributors see their respective replacement shipments
    d1_ships = client.get("/api/shipments", headers=d1_h).json()
    d2_ships = client.get("/api/shipments", headers=d2_h).json()
    assert len(d1_ships) == 1
    assert len(d2_ships) == 1

    # Restore Partner B stock to 40 available for concurrent sourcing check
    with SessionLocal() as db:
        d_inv2 = db.get(DistributorProductInventory, ids["d_inv2_id"])
        assert d_inv2 is not None
        d_inv2.physical_stock += 40
        db.commit()

    # Concurrent sourcing on Partner B (40 units available): two simultaneous 30-unit requests never oversell
    bsr1 = client.post(
        "/api/sourcing-requests",
        headers=op_h,
        json={"order_id": order_id, "distributor_inventory_id": ids["d_inv2_id"], "requested_qty": 30, "idempotency_key": "conc13-1"},
    ).json()["id"]
    bsr2 = client.post(
        "/api/sourcing-requests",
        headers=op_h,
        json={"order_id": order_id, "distributor_inventory_id": ids["d_inv2_id"], "requested_qty": 30, "idempotency_key": "conc13-2"},
    ).json()["id"]
    client.post(f"/api/sourcing-requests/{bsr1}/approve", headers=op_h)
    client.post(f"/api/sourcing-requests/{bsr2}/approve", headers=op_h)

    def _acc(rid):
        return client.post(
            f"/api/distributor/me/sourcing-requests/{rid}/accept",
            headers=d2_h,
            json={"accepted_qty": 30},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_acc, bsr1)
        f2 = pool.submit(_acc, bsr2)
        r1, r2 = f1.result(), f2.result()

    assert sorted([r1.status_code, r2.status_code]) == [200, 409]
