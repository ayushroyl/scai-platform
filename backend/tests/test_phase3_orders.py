"""Phase 3 tests: Customer Orders, Multi-Warehouse Allocation, Concurrency, RBAC & Agent Integration."""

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
from app.models import CustomerNotification, Inventory, Product, User, Warehouse
from agentic_ai.agents.distribution_agent import DistributionAgent
from agentic_ai.agents.inventory_agent import InventoryAgent
from agentic_ai.schemas.agent_responses import AgentTask


@pytest.fixture()
def phase3_env(tmp_path: Path):
    db_path = tmp_path / "phase3_test.db"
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
        cust1 = User(username="cust1@scai.ai", password_hash=pw, role="customer")
        cust2 = User(username="cust2@scai.ai", password_hash=pw, role="customer")
        viewer = User(username="viewer@scai.ai", password_hash=pw, role="viewer")
        operator = User(username="op@scai.ai", password_hash=pw, role="operator")
        db.add_all([cust1, cust2, viewer, operator])
        db.flush()

        p_a = Product(sku="FOODS_1_001", name="Product A", unit_cost=Decimal("10.00"))
        p_b = Product(sku="FOODS_1_004", name="Product B", unit_cost=Decimal("15.00"))
        p_c = Product(sku="HOBBIES_1_001", name="Product C", unit_cost=Decimal("25.00"))
        p_d = Product(sku="HOUSEHOLD_1_001", name="Product D", unit_cost=Decimal("18.00"))
        wh1 = Warehouse(code="WH-1", name="Warehouse 1", location="Bengaluru")
        wh2 = Warehouse(code="WH-2", name="Warehouse 2", location="Mumbai")
        db.add_all([p_a, p_b, p_c, p_d, wh1, wh2])
        db.flush()

        # Product A: 100 on-hand across WH1 (60 avail) + WH2 (40 avail)
        inv_a1 = Inventory(
            product_id=p_a.id, warehouse_id=wh1.id,
            on_hand_qty=70, reserved_qty=5, damaged_qty=5, incoming_qty=50, available_stock=60, lead_time_days=2,
        )
        inv_a2 = Inventory(
            product_id=p_a.id, warehouse_id=wh2.id,
            on_hand_qty=40, reserved_qty=0, damaged_qty=0, incoming_qty=0, available_stock=40, lead_time_days=4,
        )
        # Product B: 100 on-hand - 20 reserved - 5 damaged = 75 available (+ 100 incoming excluded!)
        inv_b1 = Inventory(
            product_id=p_b.id, warehouse_id=wh1.id,
            on_hand_qty=100, reserved_qty=20, damaged_qty=5, incoming_qty=100, available_stock=75, lead_time_days=3,
        )
        # Product C: 10 available for concurrency test
        inv_c1 = Inventory(
            product_id=p_c.id, warehouse_id=wh1.id,
            on_hand_qty=10, reserved_qty=0, damaged_qty=0, incoming_qty=30, available_stock=10, lead_time_days=2,
        )
        # Product D: 0 available (5 on-hand, 3 reserved, 2 damaged, 40 incoming excluded) -> complete shortage
        inv_d1 = Inventory(
            product_id=p_d.id, warehouse_id=wh1.id,
            on_hand_qty=5, reserved_qty=3, damaged_qty=2, incoming_qty=40, available_stock=0, lead_time_days=2,
        )
        db.add_all([inv_a1, inv_a2, inv_b1, inv_c1, inv_d1])
        db.commit()

        tokens = {
            "cust1": issue_token(cust1),
            "cust2": issue_token(cust2),
            "viewer": issue_token(viewer),
            "operator": issue_token(operator),
        }
        ids = {
            "p_a": p_a.id, "p_b": p_b.id, "p_c": p_c.id, "p_d": p_d.id,
            "wh1": wh1.id, "wh2": wh2.id,
        }

    client = TestClient(app)
    try:
        yield client, Session, tokens, ids
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_order_partial_and_multiwarehouse_allocation(phase3_env) -> None:
    client, Session, tokens, ids = phase3_env

    # Customer places order: Product A=100 (splits across WH1:60 + WH2:40), Product B=90 (75 avail, 15 shortage)
    resp = client.post(
        "/api/orders",
        headers=_auth(tokens["cust1"]),
        json={
            "items": [
                {"product_id": ids["p_a"], "quantity": 100},
                {"product_id": ids["p_b"], "quantity": 90},
            ],
            "idempotency_key": "ORDER-TEST-001",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["status"] == "PARTIALLY_ALLOCATED"
    assert data["total_ordered_qty"] == 190
    assert data["total_allocated_qty"] == 175
    assert data["total_shortage_qty"] == 15

    by_prod = {item["product_id"]: item for item in data["items"]}
    assert by_prod[ids["p_a"]]["allocated_qty"] == 100
    assert len(by_prod[ids["p_a"]]["allocations"]) == 2
    assert by_prod[ids["p_b"]]["allocated_qty"] == 75
    assert by_prod[ids["p_b"]]["shortage_qty"] == 15

    # Idempotent retry returns exact same order without double-reserving
    retry = client.post(
        "/api/orders",
        headers=_auth(tokens["cust1"]),
        json={
            "items": [{"product_id": ids["p_a"], "quantity": 100}],
            "idempotency_key": "ORDER-TEST-001",
        },
    )
    assert retry.status_code == 201
    assert retry.json()["id"] == data["id"]

    # Notification persisted for future WebSocket delivery
    with Session() as db:
        notifs = db.query(CustomerNotification).filter_by(order_id=data["id"]).all()
        assert len(notifs) == 1
        assert notifs[0].category == "ORDER_PARTIAL_ALLOCATION"


def test_order_cancellation_releases_reservations_once(phase3_env) -> None:
    client, _, tokens, ids = phase3_env

    created = client.post(
        "/api/orders",
        headers=_auth(tokens["cust1"]),
        json={"items": [{"product_id": ids["p_b"], "quantity": 25}]},
    ).json()
    assert created["status"] == "FULLY_ALLOCATED"

    # Available stock for Product B dropped from 75 -> 50
    avail_after = client.get(
        f"/api/inventory/availability?product_id={ids['p_b']}",
        headers=_auth(tokens["operator"]),
    ).json()
    assert avail_after[0]["available_stock"] == 50

    # Cancel releases 25 back -> 75 available
    cancelled = client.post(
        f"/api/orders/{created['id']}/cancel",
        headers=_auth(tokens["cust1"]),
        json={"reason": "Customer changed mind"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    avail_restored = client.get(
        f"/api/inventory/availability?product_id={ids['p_b']}",
        headers=_auth(tokens["operator"]),
    ).json()
    assert avail_restored[0]["available_stock"] == 75

    # Double cancellation prevented
    double_cancel = client.post(
        f"/api/orders/{created['id']}/cancel",
        headers=_auth(tokens["cust1"]),
    )
    assert double_cancel.status_code == 409


def test_concurrent_orders_never_oversell(phase3_env) -> None:
    client, _, tokens, ids = phase3_env

    def _place(tok_key: str):
        return client.post(
            "/api/orders",
            headers=_auth(tokens[tok_key]),
            json={"items": [{"product_id": ids["p_c"], "quantity": 8}]},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_place, "cust1")
        f2 = pool.submit(_place, "cust2")
        r1 = f1.result()
        r2 = f2.result()

    assert r1.status_code == 201 and r2.status_code == 201
    total_allocated = r1.json()["total_allocated_qty"] + r2.json()["total_allocated_qty"]
    # Only 10 units existed -> total allocated across both orders can never exceed 10
    assert total_allocated == 10


def test_rbac_ownership_and_validation(phase3_env) -> None:
    client, _, tokens, ids = phase3_env

    # Invalid product & quantity
    assert client.post(
        "/api/orders",
        headers=_auth(tokens["cust1"]),
        json={"items": [{"product_id": 99999, "quantity": 5}]},
    ).status_code == 404
    assert client.post(
        "/api/orders",
        headers=_auth(tokens["cust1"]),
        json={"items": [{"product_id": ids["p_a"], "quantity": 0}]},
    ).status_code == 422

    # Viewer cannot place orders
    assert client.post(
        "/api/orders",
        headers=_auth(tokens["viewer"]),
        json={"items": [{"product_id": ids["p_a"], "quantity": 5}]},
    ).status_code == 403

    order = client.post(
        "/api/orders",
        headers=_auth(tokens["cust1"]),
        json={"items": [{"product_id": ids["p_a"], "quantity": 5}]},
    ).json()

    # Customer 2 cannot read or cancel Customer 1's order
    assert client.get(f"/api/orders/{order['id']}", headers=_auth(tokens["cust2"])).status_code == 403
    assert client.post(f"/api/orders/{order['id']}/cancel", headers=_auth(tokens["cust2"])).status_code == 403

    # Operator can transition FULLY_ALLOCATED -> DISPATCHED -> DELIVERED; shipped/delivered cannot cancel
    assert client.patch(
        f"/api/orders/{order['id']}/status",
        headers=_auth(tokens["operator"]),
        json={"status": "DISPATCHED"},
    ).status_code == 200
    assert client.post(
        f"/api/orders/{order['id']}/cancel",
        headers=_auth(tokens["cust1"]),
    ).status_code == 409


def test_agentic_order_shortage_integration() -> None:
    inv_agent = InventoryAgent()
    inv_res = inv_agent.run(
        AgentTask(
            event_id="EVT-P3-ORD-1",
            event_type="inventory_below_reorder_point",
            target_agent="inventory_agent",
            payload={
                "product_id": "FOODS_1_001",
                "store_id": "CA_1",
                "current_stock": 20.0,
                "order_id": 101,
                "reserved_qty": 20,
                "order_shortage_qty": 15,
            },
        )
    )
    assert inv_res.status == "success"
    assert "order_allocation" in inv_res.structured_data
    assert inv_res.structured_data["order_allocation"]["order_shortage_qty"] == 15

    dist_agent = DistributionAgent()
    dist_res = dist_agent.run(
        AgentTask(
            event_id="EVT-P3-ORD-1",
            event_type="distribution_route_disruption",
            target_agent="distribution_agent",
            payload={"order_shortages": [{"product_id": "FOODS_1_001", "shortage_qty": 15}]},
        )
    )
    assert dist_res.status == "success"
    assert "order_shortage_handover" in dist_res.structured_data


def test_complete_shortage_backordered_and_single_warehouse_preference(phase3_env) -> None:
    client, _, tokens, ids = phase3_env

    # Complete shortage (0 available despite incoming_qty=40) -> BACKORDERED
    backorder = client.post(
        "/api/orders",
        headers=_auth(tokens["cust1"]),
        json={"items": [{"product_id": ids["p_d"], "quantity": 12}]},
    )
    assert backorder.status_code == 201
    b_data = backorder.json()
    assert b_data["status"] == "BACKORDERED"
    assert b_data["total_ordered_qty"] == 12
    assert b_data["total_allocated_qty"] == 0
    assert b_data["total_shortage_qty"] == 12

    # Single-warehouse fit avoids fragmentation: Product A has 60 in WH1 and 40 in WH2;
    # requesting 35 should allocate all 35 from WH1 in 1 reservation (not split).
    single_wh = client.post(
        "/api/orders",
        headers=_auth(tokens["cust2"]),
        json={"items": [{"product_id": ids["p_a"], "quantity": 35}]},
    )
    assert single_wh.status_code == 201
    s_data = single_wh.json()
    assert s_data["status"] == "FULLY_ALLOCATED"
    assert len(s_data["items"][0]["allocations"]) == 1
    assert s_data["items"][0]["allocations"][0]["warehouse_id"] == ids["wh1"]
