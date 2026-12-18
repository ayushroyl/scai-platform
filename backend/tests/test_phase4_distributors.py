"""Phase 4 tests: Partner Distributor Registry, Discovery, Backup Sourcing & Concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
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
    BackupSourcingRequest,
    CustomerOrder,
    DistributorProductInventory,
    PartnerDistributor,
    Product,
    User,
)
from app.models.inventory import utcnow
from agentic_ai.agents.distribution_agent import DistributionAgent
from agentic_ai.agents.supplier_agent import SupplierAgent
from agentic_ai.schemas.agent_responses import AgentTask


@pytest.fixture()
def phase4_env(tmp_path: Path):
    db_path = tmp_path / "phase4_test.db"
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
        op = User(username="op4@scai.ai", password_hash=pw, role="operator")
        cust = User(username="cust4@scai.ai", password_hash=pw, role="customer")
        viewer = User(username="view4@scai.ai", password_hash=pw, role="viewer")
        d1_user = User(username="dist1@scai.ai", password_hash=pw, role="distributor")
        d2_user = User(username="dist2@scai.ai", password_hash=pw, role="distributor")
        d3_user = User(username="dist3@scai.ai", password_hash=pw, role="distributor")
        db.add_all([op, cust, viewer, d1_user, d2_user, d3_user])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Widget P4", unit_cost=Decimal("10.00"))
        db.add(prod)
        db.flush()

        order = CustomerOrder(
            order_number="ORD-P4-001",
            customer_user_id=cust.id,
            customer_ref=cust.username,
            status="PARTIALLY_ALLOCATED",
        )
        db.add(order)
        db.flush()

        # Distributors A (200 avail), B (150 avail), C (100 avail) for partial sourcing 400
        da = PartnerDistributor(
            distributor_code="DIST-A", name="Distributor A", owner_user_id=d1_user.id,
            location="Bengaluru", latitude=12.9716, longitude=77.5946,
            partnership_status="ACTIVE", reliability_score=0.96, last_verified_at=utcnow(),
        )
        db_dist = PartnerDistributor(
            distributor_code="DIST-B", name="Distributor B", owner_user_id=d2_user.id,
            location="Hyderabad", latitude=17.3850, longitude=78.4867,
            partnership_status="ACTIVE", reliability_score=0.92, last_verified_at=utcnow(),
        )
        dc = PartnerDistributor(
            distributor_code="DIST-C", name="Distributor C", owner_user_id=d3_user.id,
            location="Chennai", latitude=None, longitude=None,
            partnership_status="ACTIVE", reliability_score=0.88, last_verified_at=utcnow(),
        )
        dsusp = PartnerDistributor(
            distributor_code="DIST-SUSP", name="Suspended Dist",
            location="Delhi", partnership_status="SUSPENDED", reliability_score=0.50,
        )
        db.add_all([da, db_dist, dc, dsusp])
        db.flush()

        inv_a = DistributorProductInventory(
            distributor_id=da.id, product_id=prod.id,
            physical_stock=220, reserved_stock=10, damaged_stock=10, available_stock=200,
            unit_price=Decimal("11.00"), lead_time_days=1, last_verified_at=utcnow(),
        )
        inv_b = DistributorProductInventory(
            distributor_id=db_dist.id, product_id=prod.id,
            physical_stock=150, reserved_stock=0, damaged_stock=0, available_stock=150,
            unit_price=Decimal("11.50"), lead_time_days=2, last_verified_at=utcnow(),
        )
        inv_c = DistributorProductInventory(
            distributor_id=dc.id, product_id=prod.id,
            physical_stock=100, reserved_stock=0, damaged_stock=0, available_stock=100,
            unit_price=Decimal("12.00"), lead_time_days=3,
            last_verified_at=utcnow() - timedelta(hours=100),  # stale (>72h)
        )
        inv_susp = DistributorProductInventory(
            distributor_id=dsusp.id, product_id=prod.id,
            physical_stock=500, reserved_stock=0, damaged_stock=0, available_stock=500,
            unit_price=Decimal("9.00"), lead_time_days=1, last_verified_at=utcnow(),
        )
        db.add_all([inv_a, inv_b, inv_c, inv_susp])
        db.commit()

        tokens = {
            "op": issue_token(op),
            "cust": issue_token(cust),
            "viewer": issue_token(viewer),
            "d1": issue_token(d1_user),
            "d2": issue_token(d2_user),
            "d3": issue_token(d3_user),
        }
        ids = {
            "prod": prod.id,
            "order": order.id,
            "da": da.id,
            "dc": dc.id,
            "inv_a": inv_a.id,
            "inv_c": inv_c.id,
            "inv_susp": inv_susp.id,
        }

    client = TestClient(app)
    try:
        yield client, Session, tokens, ids
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_registry_duplicate_and_suspended_exclusion(phase4_env) -> None:
    client, _, tokens, ids = phase4_env

    # Duplicate distributor code rejected
    dup = client.post(
        "/api/distributors",
        headers=_auth(tokens["op"]),
        json={"distributor_code": "DIST-A", "name": "Dup", "location": "Bengaluru"},
    )
    assert dup.status_code == 409

    # Suspended distributor cannot receive sourcing requests
    susp_req = client.post(
        "/api/sourcing-requests",
        headers=_auth(tokens["op"]),
        json={"distributor_inventory_id": ids["inv_susp"], "requested_qty": 10},
    )
    assert susp_req.status_code == 409


def test_discovery_ranking_partial_sourcing_and_missing_coords(phase4_env) -> None:
    client, _, tokens, ids = phase4_env

    resp = client.post(
        "/api/sourcing/recommendations",
        headers=_auth(tokens["op"]),
        json={
            "product_id": ids["prod"],
            "required_qty": 400,
            "target_lat": 12.9716,
            "target_lng": 77.5946,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_fulfillable_qty"] == 400
    assert data["remaining_shortage_qty"] == 0
    assert data["partial_sourcing_required"] is True

    # Suspended distributor is excluded; plan uses A (200) + B (150) + C (50) = 400
    plan = data["recommended_plan"]
    assert len(plan) == 3
    assert [c["distributor_code"] for c in plan] == ["DIST-A", "DIST-B", "DIST-C"]
    assert [c["recommended_fulfill_qty"] for c in plan] == [200, 150, 50]
    # DIST-C lacks coordinates and has stale stock -> explicitly noted in limitations
    assert any("Coordinates unavailable" in msg for msg in plan[2]["limitations"])
    assert any("stale" in msg.lower() for msg in plan[2]["limitations"])


def test_sourcing_lifecycle_approval_partial_accept_and_cancel_release(phase4_env) -> None:
    client, _, tokens, ids = phase4_env

    # Operator creates proposal (PENDING_APPROVAL)
    created = client.post(
        "/api/sourcing-requests",
        headers=_auth(tokens["op"]),
        json={
            "distributor_inventory_id": ids["inv_a"],
            "requested_qty": 80,
            "order_id": ids["order"],
            "idempotency_key": "bsr-lifecycle-1",
        },
    )
    assert created.status_code == 201
    req = created.json()
    assert req["status"] == "PENDING_APPROVAL"

    # Distributor cannot accept before operator approval
    premature = client.post(
        f"/api/distributor/me/sourcing-requests/{req['id']}/accept",
        headers=_auth(tokens["d1"]),
    )
    assert premature.status_code == 409

    # Operator approves and sends to distributor
    approved = client.post(
        f"/api/sourcing-requests/{req['id']}/approve",
        headers=_auth(tokens["op"]),
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "SENT_TO_DISTRIBUTOR"

    # Distributor partially accepts 60/80 -> RESERVED
    accepted = client.post(
        f"/api/distributor/me/sourcing-requests/{req['id']}/accept",
        headers=_auth(tokens["d1"]),
        json={"accepted_qty": 60},
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "RESERVED"
    assert accepted.json()["allocated_qty"] == 60

    # Repeated acceptance prevented
    repeat = client.post(
        f"/api/distributor/me/sourcing-requests/{req['id']}/accept",
        headers=_auth(tokens["d1"]),
    )
    assert repeat.status_code == 409

    # Available stock dropped from 200 -> 140
    inv_now = client.get("/api/distributor/me/inventory", headers=_auth(tokens["d1"])).json()[0]
    assert inv_now["available_stock"] == 140
    assert inv_now["reserved_stock"] == 70

    # Cancelling releases the 60 reserved units back -> 200 available
    cancelled = client.post(
        f"/api/sourcing-requests/{req['id']}/cancel",
        headers=_auth(tokens["op"]),
        json={"reason": "No longer needed"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    inv_after = client.get("/api/distributor/me/inventory", headers=_auth(tokens["d1"])).json()[0]
    assert inv_after["available_stock"] == 200
    assert inv_after["reserved_stock"] == 10


def test_concurrent_distributor_acceptance_never_oversells(phase4_env) -> None:
    client, _, tokens, ids = phase4_env
    # DIST-C has 100 available. Create & approve two requests for 80 units each.
    r1 = client.post(
        "/api/sourcing-requests",
        headers=_auth(tokens["op"]),
        json={"distributor_inventory_id": ids["inv_c"], "requested_qty": 80},
    ).json()
    r2 = client.post(
        "/api/sourcing-requests",
        headers=_auth(tokens["op"]),
        json={"distributor_inventory_id": ids["inv_c"], "requested_qty": 80},
    ).json()
    client.post(f"/api/sourcing-requests/{r1['id']}/approve", headers=_auth(tokens["op"]))
    client.post(f"/api/sourcing-requests/{r2['id']}/approve", headers=_auth(tokens["op"]))

    def _accept(req_id: int):
        return client.post(
            f"/api/distributor/me/sourcing-requests/{req_id}/accept",
            headers=_auth(tokens["d3"]),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        res1 = pool.submit(_accept, r1["id"]).result()
        res2 = pool.submit(_accept, r2["id"]).result()

    statuses = sorted([res1.status_code, res2.status_code])
    assert statuses == [200, 409]
    inv_c = client.get("/api/distributor/me/inventory", headers=_auth(tokens["d3"])).json()[0]
    assert inv_c["reserved_stock"] == 80
    assert inv_c["available_stock"] == 20


def test_security_ownership_csv_import_and_agents(phase4_env) -> None:
    client, _, tokens, ids = phase4_env

    # Customer & Viewer cannot access operator distributor routes
    assert client.get("/api/distributors", headers=_auth(tokens["cust"])).status_code == 403
    assert client.get("/api/distributors", headers=_auth(tokens["viewer"])).status_code == 403
    assert client.get("/api/distributor/me", headers=_auth(tokens["cust"])).status_code == 403

    # Distributor 2 cannot accept Distributor 1's request
    req = client.post(
        "/api/sourcing-requests",
        headers=_auth(tokens["op"]),
        json={"distributor_inventory_id": ids["inv_a"], "requested_qty": 10},
    ).json()
    client.post(f"/api/sourcing-requests/{req['id']}/approve", headers=_auth(tokens["op"]))
    assert (
        client.post(
            f"/api/distributor/me/sourcing-requests/{req['id']}/accept",
            headers=_auth(tokens["d2"]),
        ).status_code
        == 403
    )

    # CSV import validation & duplicate detection
    csv_payload = (
        "distributor_code,sku,physical_stock,reserved_stock,damaged_stock,unit_price,lead_time_days,is_synthetic\n"
        "DIST-B,FOODS_1_001,300,20,10,11.25,2,true\n"
        "DIST-B,FOODS_1_001,300,20,10,11.25,2,true\n"
    )
    imp = client.post(
        "/api/distributors/import-csv",
        headers=_auth(tokens["op"]),
        json={"csv_text": csv_payload},
    )
    assert imp.status_code == 200
    assert imp.json()["imported_count"] == 1
    assert imp.json()["error_count"] == 1

    # Agents integrate cleanly
    dist_agent = DistributionAgent()
    d_out = dist_agent.run(
        AgentTask(
            event_id="EVT-P4-1",
            event_type="inventory_below_reorder_point",
            target_agent="distribution_agent",
            payload={
                "backup_discovery": {
                    "required_qty": 400,
                    "total_fulfillable_qty": 400,
                    "recommended_plan": [
                        {"distributor_name": "Distributor A", "recommended_fulfill_qty": 200}
                    ],
                }
            },
        )
    )
    assert d_out.status == "success"
    assert "backup_sourcing" in d_out.structured_data

    sup_agent = SupplierAgent()
    s_out = sup_agent.run(
        AgentTask(
            event_id="EVT-P4-1",
            event_type="supplier_reliability_deteriorated",
            target_agent="supplier_agent",
            payload={
                "partner_distributors": [
                    {"distributor_code": "DIST-A", "partnership_status": "ACTIVE", "last_verified_at": "2026-12-18"}
                ]
            },
        )
    )
    assert s_out.status == "success"
    assert s_out.structured_data["operational_partners_evaluated"] is True
    assert s_out.data_quality.historical_data_used is False
