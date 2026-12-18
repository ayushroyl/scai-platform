"""Phase 7 tests: Intelligent Shipment Reconciliation, Goods Receipt & Concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from agentic_ai.agents.shipment_agent import ShipmentAgent
from agentic_ai.schemas.agent_responses import AgentTask
from app.models import (
    CustomerNotification,
    CustomerOrder,
    CustomerOrderItem,
    DisruptionEvent,
    Inventory,
    InventoryTransaction,
    Product,
    PurchaseOrder,
    Shipment,
    ShipmentReceipt,
    ShipmentReconciliation,
    User,
    Warehouse,
)


@pytest.fixture()
def phase7_env(tmp_path: Path):
    db_path = tmp_path / "phase7_test.db"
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
        op = User(username="op7@scai.ai", password_hash=pw, role="operator")
        cust = User(username="cust7@scai.ai", password_hash=pw, role="customer")
        viewer = User(username="view7@scai.ai", password_hash=pw, role="viewer")
        db.add_all([op, cust, viewer])
        db.flush()

        prod1 = Product(sku="FOODS_1_001", name="Widget P7A", unit_cost=Decimal("10.00"))
        prod2 = Product(sku="FOODS_1_002", name="Widget P7B", unit_cost=Decimal("15.00"))
        wh = Warehouse(
            code="WH-P7-1",
            name="WH-P7-Central",
            location="Los Angeles, CA",
            latitude=34.05,
            longitude=-118.25,
        )
        db.add_all([prod1, prod2, wh])
        db.flush()

        inv1 = Inventory(
            product_id=prod1.id,
            warehouse_id=wh.id,
            on_hand_qty=100,
            reserved_qty=0,
            damaged_qty=0,
            available_stock=100,
            reorder_point=20,
            safety_stock=10,
        )
        inv2 = Inventory(
            product_id=prod2.id,
            warehouse_id=wh.id,
            on_hand_qty=50,
            reserved_qty=0,
            damaged_qty=0,
            available_stock=50,
            reorder_point=10,
            safety_stock=5,
        )
        db.add_all([inv1, inv2])

        order = CustomerOrder(
            order_number="ORD-P7-1001",
            customer_user_id=cust.id,
            customer_ref=cust.username,
            warehouse_id=wh.id,
            status="CONFIRMED",
        )
        db.add(order)
        db.flush()
        db.add(
            CustomerOrderItem(
                order_id=order.id,
                product_id=prod1.id,
                ordered_qty=1000,
                allocated_qty=100,
                shortage_qty=900,
                unit_price=Decimal("10.00"),
            )
        )

        s1 = Shipment(
            tracking_id="SH-P7-001",
            product_name="Widget P7A",
            quantity=1000,
            origin="Los Angeles, CA",
            destination="San Francisco, CA",
            current_location="Bakersfield, CA",
            status="IN_TRANSIT",
            order_id=order.id,
            origin_warehouse_id=wh.id,
            loaded_qty=1000,
        )
        s2 = Shipment(
            tracking_id="SH-P7-002",
            product_name="Widget P7A",
            quantity=200,
            origin="Los Angeles, CA",
            destination="San Diego, CA",
            current_location="Irvine, CA",
            status="IN_TRANSIT",
            origin_warehouse_id=wh.id,
            loaded_qty=200,
        )
        s3 = Shipment(
            tracking_id="SH-P7-003",
            product_name="Widget P7A",
            quantity=50,
            origin="Los Angeles, CA",
            destination="Phoenix, AZ",
            current_location="Palm Springs, CA",
            status="IN_TRANSIT",
            origin_warehouse_id=wh.id,
            loaded_qty=50,
        )
        db.add_all([s1, s2, s3])
        db.flush()

        disruption = DisruptionEvent(
            disruption_code="DISR-P7-001",
            title="Highway Flood near Depot",
            description="Reported flood affecting SH-P7-001 corridor",
            source="operator_report",
            disruption_type="FLOOD",
            verification_status="CONFIRMED",
            lifecycle_status="VERIFIED",
            severity_level="HIGH",
            shipment_id=s1.id,
            order_id=order.id,
            warehouse_id=wh.id,
            reported_by=op.id,
        )
        po = PurchaseOrder(
            po_number="PO-P7-100",
            product_id=prod1.id,
            warehouse_id=wh.id,
            supplier_ref="Supplier P7",
            ordered_qty=200,
            received_qty=0,
            status="APPROVED",
        )
        db.add_all([disruption, po])
        db.commit()

        tokens = {
            "operator": issue_token(op),
            "customer": issue_token(cust),
            "viewer": issue_token(viewer),
        }
        ids = {
            "prod1_id": prod1.id,
            "prod2_id": prod2.id,
            "wh_id": wh.id,
            "s1_id": s1.id,
            "s2_id": s2.id,
            "s3_id": s3.id,
            "order_id": order.id,
            "disruption_id": disruption.id,
            "po_id": po.id,
            "inv1_id": inv1.id,
            "op_id": op.id,
        }

    client = TestClient(app)
    yield client, SessionLocal, tokens, ids
    app.dependency_overrides.clear()


def test_partial_receipts_and_discrepancy_reconciliation(phase7_env):
    """Scenario D & G: 1000 loaded -> 400+10, 300+20, 230+20 finalized -> 930 good, 50 damaged, 20 missing."""
    client, SessionLocal, tokens, ids = phase7_env
    headers = {"Authorization": f"Bearer {tokens['operator']}"}

    # Excess over order qty (1000) without override rejected if > order
    bad_mf = client.post(
        "/api/reconciliation/manifests",
        headers=headers,
        json={
            "shipment_id": ids["s1_id"],
            "order_id": ids["order_id"],
            "product_id": ids["prod1_id"],
            "warehouse_id": ids["wh_id"],
            "expected_qty": 1000,
            "loaded_qty": 1200,
            "idempotency_key": "mf-bad-excess",
        },
    )
    assert bad_mf.status_code == 400

    # Create valid manifest for 1000 units
    mf_res = client.post(
        "/api/reconciliation/manifests",
        headers=headers,
        json={
            "shipment_id": ids["s1_id"],
            "order_id": ids["order_id"],
            "product_id": ids["prod1_id"],
            "warehouse_id": ids["wh_id"],
            "expected_qty": 1000,
            "loaded_qty": 1000,
            "carrier_ref": "TRK-991",
            "idempotency_key": "mf-s1-1000",
        },
    )
    assert mf_res.status_code == 201
    manifest_id = mf_res.json()["id"]

    # Checkpoint 1: 400 good, 10 damaged (still open -> missing_qty must stay 0)
    r1 = client.post(
        "/api/reconciliation/receipts",
        headers=headers,
        json={
            "manifest_id": manifest_id,
            "good_received_qty": 400,
            "damaged_received_qty": 10,
            "idempotency_key": "rcpt-s1-1",
        },
    )
    assert r1.status_code == 201
    rec1 = r1.json()["reconciliation"]
    assert rec1["total_good_received"] == 400
    assert rec1["total_damaged_received"] == 10
    assert rec1["remaining_qty"] == 590
    assert rec1["missing_qty"] == 0
    assert rec1["investigation_status"] == "PARTIALLY_RECEIVED"

    # Checkpoint 2: 300 good, 20 damaged
    r2 = client.post(
        "/api/reconciliation/receipts",
        headers=headers,
        json={
            "manifest_id": manifest_id,
            "good_received_qty": 300,
            "damaged_received_qty": 20,
            "idempotency_key": "rcpt-s1-2",
        },
    )
    assert r2.status_code == 201
    rec2 = r2.json()["reconciliation"]
    assert rec2["total_good_received"] == 700
    assert rec2["total_damaged_received"] == 30
    assert rec2["remaining_qty"] == 270
    assert rec2["missing_qty"] == 0

    # Checkpoint 3: 230 good, 20 damaged + finalize -> 20 missing
    r3 = client.post(
        "/api/reconciliation/receipts",
        headers=headers,
        json={
            "manifest_id": manifest_id,
            "good_received_qty": 230,
            "damaged_received_qty": 20,
            "finalize_reconciliation": True,
            "discrepancy_reason": "Shortage & transit damage observed at dock",
            "idempotency_key": "rcpt-s1-3",
        },
    )
    assert r3.status_code == 201
    rec3 = r3.json()["reconciliation"]
    assert rec3["total_good_received"] == 930
    assert rec3["total_damaged_received"] == 50
    assert rec3["missing_qty"] == 20
    assert rec3["remaining_qty"] == 0
    assert rec3["investigation_status"] == "DISCREPANCY_DETECTED"
    assert rec3["disruption_id"] == ids["disruption_id"]

    # Verify inventory credited ONLY good (100 initial + 930 = 1030), never damaged/missing
    with SessionLocal() as db:
        inv = db.get(Inventory, ids["inv1_id"])
        assert inv.available_stock == 1030
        notifs = list(db.scalars(select(CustomerNotification)).all())
        assert len(notifs) >= 1

    # Investigate & resolve discrepancy
    inv_res = client.patch(
        f"/api/reconciliation/records/{rec3['id']}/investigate",
        headers=headers,
        json={
            "investigation_status": "RESOLVED",
            "assigned_operator_id": ids["op_id"],
            "root_cause": "verified_transit_damage_and_short_ship",
            "investigation_notes": "Dock tally confirmed 50 damaged, 20 unshipped.",
            "evidence_reference": "DOCK-AUDIT-77",
        },
    )
    assert inv_res.status_code == 200
    assert inv_res.json()["investigation_status"] == "RESOLVED"


def test_duplicate_idempotency_and_rbac(phase7_env):
    """Scenario A & RBAC: Duplicate receipt idempotency + viewer 403 rejection."""
    client, SessionLocal, tokens, ids = phase7_env
    op_headers = {"Authorization": f"Bearer {tokens['operator']}"}
    viewer_headers = {"Authorization": f"Bearer {tokens['viewer']}"}

    # Viewer blocked
    v_res = client.get("/api/reconciliation/overview", headers=viewer_headers)
    assert v_res.status_code == 403

    mf_res = client.post(
        "/api/reconciliation/manifests",
        headers=op_headers,
        json={
            "shipment_id": ids["s2_id"],
            "product_id": ids["prod1_id"],
            "warehouse_id": ids["wh_id"],
            "loaded_qty": 200,
            "idempotency_key": "mf-s2-200",
        },
    )
    assert mf_res.status_code == 201
    manifest_id = mf_res.json()["id"]

    # Same idempotency key twice -> only 150 credited once
    r1 = client.post(
        "/api/reconciliation/receipts",
        headers=op_headers,
        json={
            "manifest_id": manifest_id,
            "good_received_qty": 150,
            "damaged_received_qty": 0,
            "idempotency_key": "rcpt-idem-dup",
        },
    )
    r2 = client.post(
        "/api/reconciliation/receipts",
        headers=op_headers,
        json={
            "manifest_id": manifest_id,
            "good_received_qty": 150,
            "damaged_received_qty": 0,
            "idempotency_key": "rcpt-idem-dup",
        },
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["receipt"]["id"] == r2.json()["receipt"]["id"]
    assert r2.json()["reconciliation"]["total_good_received"] == 150

    with SessionLocal() as db:
        inv = db.get(Inventory, ids["inv1_id"])
        assert inv.available_stock == 250  # 100 initial + 150 once


def test_concurrent_receipts_and_order_reservation_safety(phase7_env):
    """Scenarios B, C & E: Concurrent receipt submissions never exceed loaded_qty; concurrent order + PO receipt safe."""
    client, SessionLocal, tokens, ids = phase7_env
    op_headers = {"Authorization": f"Bearer {tokens['operator']}"}
    cust_headers = {"Authorization": f"Bearer {tokens['customer']}"}

    mf_res = client.post(
        "/api/reconciliation/manifests",
        headers=op_headers,
        json={
            "shipment_id": ids["s2_id"],
            "product_id": ids["prod1_id"],
            "warehouse_id": ids["wh_id"],
            "loaded_qty": 100,
            "idempotency_key": "mf-conc-100",
        },
    )
    assert mf_res.status_code == 201
    manifest_id = mf_res.json()["id"]

    def _submit_receipt(idx: int):
        return client.post(
            "/api/reconciliation/receipts",
            headers=op_headers,
            json={
                "manifest_id": manifest_id,
                "good_received_qty": 70,
                "damaged_received_qty": 0,
                "idempotency_key": f"rcpt-conc-{idx}",
            },
        )

    def _place_order():
        return client.post(
            "/api/orders",
            headers=cust_headers,
            json={
                "warehouse_id": ids["wh_id"],
                "idempotency_key": "ord-conc-p7",
                "items": [{"product_id": ids["prod1_id"], "quantity": 50}],
            },
        )

    def _receive_po():
        return client.post(
            f"/api/purchase-orders/{ids['po_id']}/receive",
            headers=op_headers,
            json={"received_qty": 40, "idempotency_key": "po-conc-p7"},
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        f1 = pool.submit(_submit_receipt, 1)
        f2 = pool.submit(_submit_receipt, 2)
        f3 = pool.submit(_place_order)
        f4 = pool.submit(_receive_po)
        res1, res2, ord_res, po_res = (
            f1.result(),
            f2.result(),
            f3.result(),
            f4.result(),
        )

    statuses = sorted([res1.status_code, res2.status_code])
    assert statuses == [201, 409]
    assert ord_res.status_code == 201
    assert po_res.status_code == 200

    with SessionLocal() as db:
        recon = db.scalar(
            select(ShipmentReconciliation).where(
                ShipmentReconciliation.manifest_id == manifest_id
            )
        )
        assert recon.total_good_received == 70
        assert recon.remaining_qty == 30


def test_receipt_reversal_and_multiproduct_manifest_and_agent(phase7_env):
    """Scenario F & G: Receipt reversal uses compensating OUT transaction; multi-product manifest lines; ShipmentAgent reconciliation context."""
    client, SessionLocal, tokens, ids = phase7_env
    headers = {"Authorization": f"Bearer {tokens['operator']}"}

    # Multi-product manifest on s3
    mf_res = client.post(
        "/api/reconciliation/manifests",
        headers=headers,
        json={
            "shipment_id": ids["s3_id"],
            "warehouse_id": ids["wh_id"],
            "lines": [
                {"product_id": ids["prod1_id"], "expected_qty": 30, "loaded_qty": 30},
                {"product_id": ids["prod2_id"], "expected_qty": 20, "loaded_qty": 20},
            ],
            "idempotency_key": "mf-multi-s3",
        },
    )
    assert mf_res.status_code == 201
    mf_data = mf_res.json()
    assert mf_data["loaded_qty"] == 50
    assert len(mf_data["lines"]) == 2

    # Record receipt of 25 units for prod1
    r_res = client.post(
        "/api/reconciliation/receipts",
        headers=headers,
        json={
            "manifest_id": mf_data["id"],
            "product_id": ids["prod1_id"],
            "good_received_qty": 25,
            "damaged_received_qty": 0,
            "idempotency_key": "rcpt-s3-1",
        },
    )
    assert r_res.status_code == 201
    receipt_id = r_res.json()["receipt"]["id"]

    # Reverse the receipt -> compensating OUT transaction, stock returns to 100
    rev_res = client.post(
        f"/api/reconciliation/receipts/{receipt_id}/reverse",
        headers=headers,
        json={"reason": "Miscounted pallet at receiving bay"},
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["receipt"]["verification_status"] == "REVERSED"
    assert rev_res.json()["reconciliation"]["total_good_received"] == 0
    assert rev_res.json()["reconciliation"]["remaining_qty"] == 50

    with SessionLocal() as db:
        inv = db.get(Inventory, ids["inv1_id"])
        assert inv.available_stock == 100
        txs = list(
            db.scalars(
                select(InventoryTransaction).where(
                    InventoryTransaction.inventory_id == ids["inv1_id"]
                )
            ).all()
        )
        tx_types = [t.transaction_type for t in txs]
        assert "IN" in tx_types and "OUT" in tx_types
        # Original receipt is preserved (not deleted)
        assert db.get(ShipmentReceipt, receipt_id) is not None

    # Overview & metrics endpoints
    ov = client.get("/api/reconciliation/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["total_manifests"] == 1

    # ShipmentAgent surfaces reconciliation discrepancy context
    agent = ShipmentAgent()
    resp = agent.run(
        AgentTask(
            event_id="EVT-P7-RECON",
            event_type="shipment_delayed",
            target_agent="shipment_agent",
            payload={
                "shipment_id": "SH-P7-001",
                "scheduled_shipping_days": 2,
                "shipping_mode": "Second Class",
                "order_item_quantity": 2,
                "product_price": 50.0,
                "sales": 100.0,
                "latitude": 34.05,
                "longitude": -118.25,
                "reconciliation": {
                    "missing_qty": 20,
                    "damaged_received_qty": 50,
                    "investigation_status": "DISCREPANCY_DETECTED",
                },
            },
        )
    )
    assert resp.status == "success"
    assert resp.structured_data["escalated"] is True
    assert any("Goods receipt discrepancy detected" in f for f in resp.findings)
