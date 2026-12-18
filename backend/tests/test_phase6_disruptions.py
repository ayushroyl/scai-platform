"""Phase 6 tests: Calamity & Disruption Management, Impact Analysis, Recovery & Concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import (
    CustomerOrder,
    CustomerOrderItem,
    DisruptionEvent,
    DistributorProductInventory,
    Inventory,
    PartnerDistributor,
    Product,
    Shipment,
    User,
    Warehouse,
)
from app.models.inventory import utcnow
from agentic_ai.agents.shipment_agent import ShipmentAgent
from agentic_ai.schemas.agent_responses import AgentTask


@pytest.fixture()
def phase6_env(tmp_path: Path):
    db_path = tmp_path / "phase6_test.db"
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
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db

    with Session() as db:
        pw = hasher.hash("TestPass123!")
        op = User(username="op6@scai.ai", password_hash=pw, role="operator")
        cust = User(username="cust6@scai.ai", password_hash=pw, role="customer")
        viewer = User(username="view6@scai.ai", password_hash=pw, role="viewer")
        db.add_all([op, cust, viewer])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Widget P6", unit_cost=Decimal("10.00"))
        wh1 = Warehouse(code="WH-P6-1", name="Bengaluru Hub", location="Bengaluru", latitude=12.9716, longitude=77.5946)
        wh2 = Warehouse(code="WH-P6-2", name="Mumbai Hub", location="Mumbai", latitude=19.0760, longitude=72.8777)
        db.add_all([prod, wh1, wh2])
        db.flush()
        op.assigned_warehouse_id = wh1.id
        viewer.assigned_warehouse_id = wh1.id

        inv1 = Inventory(
            product_id=prod.id, warehouse_id=wh1.id,
            on_hand_qty=200, reserved_qty=0, damaged_qty=0, available_stock=200, lead_time_days=2,
        )
        inv2 = Inventory(
            product_id=prod.id, warehouse_id=wh2.id,
            on_hand_qty=80, reserved_qty=0, damaged_qty=0, available_stock=80, lead_time_days=3,
        )
        db.add_all([inv1, inv2])
        db.flush()

        order = CustomerOrder(
            order_number="ORD-P6-001",
            customer_user_id=cust.id,
            customer_ref=cust.username,
            warehouse_id=wh1.id,
            status="DISPATCHED",
        )
        db.add(order)
        db.flush()
        db.add(
            CustomerOrderItem(
                order_id=order.id,
                product_id=prod.id,
                ordered_qty=500,
                allocated_qty=500,
                shortage_qty=0,
                unit_price=Decimal("10.00"),
            )
        )

        shipment = Shipment(
            tracking_id="SCAI-P6-001",
            product_name="Widget P6",
            quantity=500,
            origin="Bengaluru",
            destination="Hyderabad",
            current_location="Anantapur",
            status="DELAYED",
            order_id=order.id,
            origin_warehouse_id=wh1.id,
            loaded_qty=500,
        )
        db.add(shipment)
        db.flush()

        dist = PartnerDistributor(
            distributor_code="DIST-P6-1", name="Emergency Partner",
            location="Chennai", latitude=13.0827, longitude=80.2707,
            partnership_status="ACTIVE", reliability_score=0.95, last_verified_at=utcnow(),
        )
        db.add(dist)
        db.flush()
        # 300 available for partial recovery (500 needed -> 300 recovered, 200 remaining)
        d_inv = DistributorProductInventory(
            distributor_id=dist.id, product_id=prod.id,
            physical_stock=300, reserved_stock=0, damaged_stock=0, available_stock=300,
            unit_price=Decimal("11.00"), lead_time_days=1, last_verified_at=utcnow(),
        )
        db.add(d_inv)
        db.commit()

        tokens = {
            "op": issue_token(op),
            "cust": issue_token(cust),
            "viewer": issue_token(viewer),
        }
        ids = {
            "prod": prod.id,
            "wh1": wh1.id,
            "wh2": wh2.id,
            "order": order.id,
            "shipment": shipment.id,
            "dist": dist.id,
            "d_inv": d_inv.id,
        }

    client = TestClient(app)
    try:
        yield client, Session, tokens, ids
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_disruption_lifecycle_impact_partial_recovery_and_duplicate_idempotency(phase6_env) -> None:
    client, Session, tokens, ids = phase6_env

    # Scenario B: Duplicate disruption ingestion with same idempotency_key
    payload = {
        "disruption_type": "Flood",
        "title": "Highway Flood Closure",
        "severity_level": "CRITICAL",
        "shipment_id": ids["shipment"],
        "order_id": ids["order"],
        "reported_affected_qty": 500,
        "evidence_reference": "AUTH-ALERT-101",
        "is_synthetic": True,
        "idempotency_key": "disr-idem-001",
    }
    r1 = client.post("/api/disruptions/incidents", headers=_auth(tokens["op"]), json=payload)
    r2 = client.post("/api/disruptions/incidents", headers=_auth(tokens["op"]), json=payload)
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]
    disr_id = r1.json()["id"]
    assert r1.json()["verification_status"] == "REPORTED"
    assert r1.json()["confirmed_damage_qty"] == 0

    # Scenario D: Overlapping disruption on same shipment detected without duplicating shipment counts
    r_overlap = client.post(
        "/api/disruptions/incidents",
        headers=_auth(tokens["op"]),
        json={
            "disruption_type": "Road closure",
            "title": "Bridge Closure",
            "severity_level": "HIGH",
            "shipment_id": ids["shipment"],
            "reported_affected_qty": 500,
            "idempotency_key": "disr-idem-002",
        },
    )
    assert r_overlap.status_code == 201

    # Verify & run Impact Analysis (missing coordinates -> uncertain_route_impact=True)
    ver = client.post(
        f"/api/disruptions/incidents/{disr_id}/verify",
        headers=_auth(tokens["op"]),
        json={"confirmed_damage_qty": 500, "confirmed_missing_qty": 0},
    )
    assert ver.status_code == 200
    assert ver.json()["verification_status"] == "CONFIRMED"

    impact = client.post(f"/api/disruptions/incidents/{disr_id}/impact", headers=_auth(tokens["op"])).json()
    assert impact["uncertain_route_impact"] is True
    assert len(impact["affected_shipments"]) == 1
    assert len(impact["affected_orders"]) == 1
    assert len(impact["overlapping_disruptions"]) == 1

    # Generate recovery plans & execute Scenario F (Partial Recovery: 300/500)
    plans = client.post(
        f"/api/disruptions/incidents/{disr_id}/recovery-plans",
        headers=_auth(tokens["op"]),
        json={"product_id": ids["prod"], "required_qty": 500},
    ).json()
    backup_plan = next(p for p in plans if p["strategy_type"].startswith("BACKUP_DISTRIBUTOR"))
    assert backup_plan["replacement_qty"] == 300
    assert backup_plan["remaining_shortage_qty"] == 200

    # Scenario C: Competing recovery approvals -> only 1 succeeds (200 vs 409)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a1 = pool.submit(client.post, f"/api/recovery/plans/{backup_plan['id']}/approve", headers=_auth(tokens["op"])).result()
        a2 = pool.submit(client.post, f"/api/recovery/plans/{backup_plan['id']}/approve", headers=_auth(tokens["op"])).result()
    assert sorted([a1.status_code, a2.status_code]) == [200, 409]

    exec_res = client.post(
        f"/api/recovery/plans/{backup_plan['id']}/execute",
        headers=_auth(tokens["op"]),
        json={"idempotency_key": "exec-partial-001"},
    )
    assert exec_res.status_code == 200
    ex = exec_res.json()
    assert ex["status"] == "PARTIAL"
    assert ex["recovered_qty"] == 300
    assert ex["remaining_shortage_qty"] == 200


def test_concurrent_backup_recovery_and_rbac(phase6_env) -> None:
    client, Session, tokens, ids = phase6_env

    # RBAC: Customer & Viewer cannot access disruption recovery endpoints
    assert client.get("/api/disruptions/incidents/overview", headers=_auth(tokens["cust"])).status_code == 403
    assert client.get("/api/disruptions/incidents/overview", headers=_auth(tokens["viewer"])).status_code == 403

    # Reset distributor stock to 100 and create two 80-unit approved plans competing for the same 100 units (Scenario A)
    with Session() as db:
        d_inv = db.get(DistributorProductInventory, ids["d_inv"])
        d_inv.physical_stock = 100
        d_inv.available_stock = 100
        db.commit()

    d1 = client.post(
        "/api/disruptions/incidents",
        headers=_auth(tokens["op"]),
        json={"disruption_type": "Accident", "title": "Incident 1", "warehouse_id": ids["wh1"], "reported_affected_qty": 80, "idempotency_key": "c1"},
    ).json()
    d2 = client.post(
        "/api/disruptions/incidents",
        headers=_auth(tokens["op"]),
        json={"disruption_type": "Accident", "title": "Incident 2", "warehouse_id": ids["wh1"], "reported_affected_qty": 80, "idempotency_key": "c2"},
    ).json()

    p1 = next(
        p for p in client.post(
            f"/api/disruptions/incidents/{d1['id']}/recovery-plans",
            headers=_auth(tokens["op"]),
            json={"product_id": ids["prod"], "required_qty": 80},
        ).json()
        if p["strategy_type"].startswith("BACKUP_DISTRIBUTOR")
    )
    p2 = next(
        p for p in client.post(
            f"/api/disruptions/incidents/{d2['id']}/recovery-plans",
            headers=_auth(tokens["op"]),
            json={"product_id": ids["prod"], "required_qty": 80},
        ).json()
        if p["strategy_type"].startswith("BACKUP_DISTRIBUTOR")
    )
    client.post(f"/api/recovery/plans/{p1['id']}/approve", headers=_auth(tokens["op"]))
    client.post(f"/api/recovery/plans/{p2['id']}/approve", headers=_auth(tokens["op"]))

    def _exec(pid: int, key: str):
        return client.post(
            f"/api/recovery/plans/{pid}/execute",
            headers=_auth(tokens["op"]),
            json={"idempotency_key": key},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        e1 = pool.submit(_exec, p1["id"], "conc-exec-1").result()
        e2 = pool.submit(_exec, p2["id"], "conc-exec-2").result()

    total_recovered = e1.json()["recovered_qty"] + e2.json()["recovered_qty"]
    # Total reserved/recovered across both concurrent plans never exceeds 100
    assert total_recovered == 100

    # ShipmentAgent calamity integration
    s_agent = ShipmentAgent()
    s_out = s_agent.run(
        AgentTask(
            event_id="EVT-P6-1",
            event_type="shipment_delayed",
            target_agent="shipment_agent",
            payload={
                "shipment_id": "SH-1042",
                "scheduled_shipping_days": 2,
                "shipping_mode": "Second Class",
                "order_item_quantity": 2,
                "product_price": 99.99,
                "sales": 199.98,
                "latitude": 18.25,
                "longitude": -66.03,
                "disruption_type": "Flood",
                "verification_status": "CONFIRMED",
            },
        )
    )
    assert s_out.status == "success"
    assert any("Flood" in f for f in s_out.findings)
