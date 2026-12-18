"""Phase 5 tests: Intelligent Replenishment, Forecasting, PO Receipts, RBAC & Concurrency."""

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
    Inventory,
    PartnerDistributor,
    DistributorProductInventory,
    Product,
    PurchaseOrder,
    ReplenishmentRecommendation,
    User,
    Warehouse,
)
from app.models.inventory import utcnow
from app.services.replenishment import evaluate_replenishment
from app.services.replenishment_scheduler import ReplenishmentMonitorScheduler
from agentic_ai.agents.inventory_agent import InventoryAgent
from agentic_ai.agents.recovery_planning_agent import RecoveryPlanningAgent
from agentic_ai.schemas.agent_responses import AgentTask


@pytest.fixture()
def phase5_env(tmp_path: Path):
    db_path = tmp_path / "phase5_test.db"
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
        op = User(username="op5@scai.ai", password_hash=pw, role="operator")
        cust = User(username="cust5@scai.ai", password_hash=pw, role="customer")
        viewer = User(username="view5@scai.ai", password_hash=pw, role="viewer")
        db.add_all([op, cust, viewer])
        db.flush()

        # M5-compatible SKU with valid cost -> EOQ available
        p_m5 = Product(
            sku="FOODS_1_001",
            name="M5 Food Item",
            unit_cost=Decimal("10.00"),
            holding_rate=Decimal("0.2000"),
            ordering_cost=Decimal("50.00"),
        )
        # Non-M5 SKU with missing unit_cost -> EOQ unavailable, operational fallback forecast
        p_custom = Product(
            sku="CUSTOM-NO-COST",
            name="Custom No Cost",
            unit_cost=Decimal("0.00"),
            holding_rate=Decimal("0.2000"),
            ordering_cost=Decimal("50.00"),
        )
        wh = Warehouse(code="CA_1", name="CA Warehouse 1", location="California")
        db.add_all([p_m5, p_custom, wh])
        db.flush()

        # Inv 1: low available stock (2), 0 incoming -> below ROP
        inv1 = Inventory(
            product_id=p_m5.id, warehouse_id=wh.id,
            on_hand_qty=12, reserved_qty=5, damaged_qty=5, incoming_qty=0,
            available_stock=2, safety_stock=15, lead_time_days=4,
        )
        # Inv 2: 10 available + 1 APPROVED PO for 30 + 1 DRAFT PO for 50 (DRAFT excluded!)
        inv2 = Inventory(
            product_id=p_custom.id, warehouse_id=wh.id,
            on_hand_qty=10, reserved_qty=0, damaged_qty=0, incoming_qty=30,
            available_stock=10, safety_stock=12, lead_time_days=3,
        )
        db.add_all([inv1, inv2])
        db.flush()

        po_approved = PurchaseOrder(
            po_number="PO-EXIST-APP",
            product_id=p_custom.id,
            warehouse_id=wh.id,
            supplier_ref="Supplier X",
            ordered_qty=30,
            received_qty=0,
            status="APPROVED",
            expected_arrival=utcnow() - timedelta(days=1),  # overdue
        )
        po_draft = PurchaseOrder(
            po_number="PO-EXIST-DRAFT",
            product_id=p_custom.id,
            warehouse_id=wh.id,
            supplier_ref="Supplier X",
            ordered_qty=50,
            received_qty=0,
            status="DRAFT",
        )
        db.add_all([po_approved, po_draft])

        # Active partner distributor for p_m5
        dist = PartnerDistributor(
            distributor_code="DIST-P5-1", name="Partner East",
            location="Nevada", partnership_status="ACTIVE",
            reliability_score=0.94, last_verified_at=utcnow(),
        )
        db.add(dist)
        db.flush()
        d_inv = DistributorProductInventory(
            distributor_id=dist.id, product_id=p_m5.id,
            physical_stock=200, reserved_stock=0, damaged_stock=0, available_stock=200,
            unit_price=Decimal("10.50"), lead_time_days=2, last_verified_at=utcnow(),
        )
        db.add(d_inv)
        db.commit()

        tokens = {
            "op": issue_token(op),
            "cust": issue_token(cust),
            "viewer": issue_token(viewer),
        }
        ids = {"p_m5": p_m5.id, "p_custom": p_custom.id, "wh": wh.id, "po_approved": po_approved.id}

    client = TestClient(app)
    try:
        yield client, Session, tokens, ids
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_replenishment_calculations_forecast_eoq_and_incoming_exclusion(phase5_env) -> None:
    _, Session, _, ids = phase5_env
    with Session() as db:
        # M5 SKU uses XGBoost forecast + EOQ + statistical safety stock
        res_m5 = evaluate_replenishment(
            db,
            product_id=ids["p_m5"],
            warehouse_id=ids["wh"],
            demand_std=1.5,
            lead_time_std=0.5,
        )
        assert res_m5["available_qty"] == 2
        assert res_m5["forecast_source"] == "M5 XGBoost (benchmark)"
        assert res_m5["safety_stock_method"] == "statistical_demand_leadtime"
        assert res_m5["eoq_available"] is True
        assert res_m5["eoq"] > 0
        assert res_m5["below_rop"] is True
        assert len(res_m5["backup_distributor_options"]) == 1

        # Custom SKU without cost -> EOQ unavailable, operational fallback, only APPROVED PO (30) counted (not DRAFT 50)
        res_custom = evaluate_replenishment(
            db, product_id=ids["p_custom"], warehouse_id=ids["wh"]
        )
        assert res_custom["eoq_available"] is False
        assert res_custom["eoq"] is None
        assert res_custom["eligible_incoming_qty"] == 30
        assert "PO-EXIST-APP" in res_custom["overdue_po_numbers"]
        assert "fallback" in res_custom["forecast_source"]


def test_duplicate_approval_and_concurrent_po_receipt_safety(phase5_env) -> None:
    client, Session, tokens, ids = phase5_env

    # Scenario E: Concurrent monitoring jobs create only 1 active recommendation
    with ThreadPoolExecutor(max_workers=2) as pool:
        m1 = pool.submit(client.post, "/api/replenishment/monitor", headers=_auth(tokens["op"])).result()
        m2 = pool.submit(client.post, "/api/replenishment/monitor", headers=_auth(tokens["op"])).result()
    assert m1.status_code == 200 and m2.status_code == 200

    recs = client.get("/api/replenishment/recommendations", headers=_auth(tokens["op"])).json()
    m5_recs = [r for r in recs if r["product_id"] == ids["p_m5"]]
    assert len(m5_recs) == 1
    rec_id = m5_recs[0]["id"]

    # Scenario C: Concurrent duplicate approvals create only ONE Purchase Order
    with ThreadPoolExecutor(max_workers=2) as pool:
        a1 = pool.submit(
            client.post,
            f"/api/replenishment/recommendations/{rec_id}/approve",
            headers=_auth(tokens["op"]),
        ).result()
        a2 = pool.submit(
            client.post,
            f"/api/replenishment/recommendations/{rec_id}/approve",
            headers=_auth(tokens["op"]),
        ).result()
    assert a1.status_code == 200 and a2.status_code == 200
    po_id = a1.json()["purchase_order"]["id"]
    assert a2.json()["purchase_order"]["id"] == po_id
    ordered_qty = a1.json()["purchase_order"]["ordered_qty"]

    # Verify exactly 1 PO created for p_m5
    with Session() as db:
        pos = db.query(PurchaseOrder).filter_by(product_id=ids["p_m5"]).all()
        assert len(pos) == 1

    # Scenario B: Concurrent PO receipts with same idempotency_key never double-credit stock
    def _receive(idem: str, qty: int):
        return client.post(
            f"/api/purchase-orders/{po_id}/receive",
            headers=_auth(tokens["op"]),
            json={"received_qty": qty, "damaged_qty": 0, "idempotency_key": idem},
        )

    partial_qty = max(1, ordered_qty // 2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        r1 = pool.submit(_receive, "rcpt-same-key", partial_qty).result()
        r2 = pool.submit(_receive, "rcpt-same-key", partial_qty).result()
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["receipt"]["id"] == r2.json()["receipt"]["id"]
    assert r2.json()["purchase_order"]["received_qty"] == partial_qty
    assert r2.json()["purchase_order"]["status"] == "PARTIALLY_RECEIVED"

    # Complete remaining receipt -> status RECEIVED & inventory available_stock increased by ordered_qty
    rem_qty = ordered_qty - partial_qty
    r_final = _receive("rcpt-final-key", rem_qty)
    assert r_final.status_code == 200
    assert r_final.json()["purchase_order"]["status"] == "RECEIVED"

    with Session() as db:
        inv = db.query(Inventory).filter_by(product_id=ids["p_m5"], warehouse_id=ids["wh"]).first()
        assert inv is not None
        assert inv.available_stock == 2 + ordered_qty


def test_phase5_rbac_and_agent_integration(phase5_env) -> None:
    client, _, tokens, _ = phase5_env

    assert client.get("/api/replenishment/overview", headers=_auth(tokens["cust"])).status_code == 403
    assert client.get("/api/replenishment/overview", headers=_auth(tokens["viewer"])).status_code == 403
    assert client.post("/api/replenishment/monitor", headers=_auth(tokens["cust"])).status_code == 403

    ov = client.get("/api/replenishment/overview", headers=_auth(tokens["op"]))
    assert ov.status_code == 200
    assert ov.json()["total_monitored"] == 2

    inv_agent = InventoryAgent()
    out = inv_agent.run(
        AgentTask(
            event_id="EVT-P5-1",
            event_type="inventory_below_reorder_point",
            target_agent="inventory_agent",
            payload={
                "product_id": "FOODS_1_001",
                "store_id": "CA_1",
                "replenishment_analysis": {
                    "available_qty": 10,
                    "eligible_incoming_qty": 0,
                    "reorder_point": 25,
                    "recommended_qty": 45,
                    "safety_stock_method": "statistical_demand_leadtime",
                },
            },
        )
    )
    assert out.status == "success"
    assert "replenishment_analysis" in out.structured_data

    rec_agent = RecoveryPlanningAgent()
    rec_out = rec_agent.run(
        AgentTask(
            event_id="EVT-P5-1",
            event_type="inventory_below_reorder_point",
            target_agent="recovery_planning_agent",
            payload={
                "replenishment_analysis": {
                    "recommended_qty": 45,
                    "estimated_lead_time_days": 4,
                    "backup_distributor_options": [{"distributor_name": "Partner East"}],
                }
            },
        )
    )
    assert rec_out.status == "success"


def test_replenishment_edge_cases_and_scheduler(phase5_env) -> None:
    client, Session, tokens, ids = phase5_env

    with Session() as db:
        # 1. Zero demand -> EOQ unavailable, safe ROP/target based on safety stock
        zero_res = evaluate_replenishment(
            db,
            product_id=ids["p_m5"],
            warehouse_id=ids["wh"],
            daily_demand_override=0.0,
        )
        assert zero_res["eoq_available"] is False
        assert zero_res["eoq"] is None
        assert zero_res["reorder_point"] == zero_res["safety_stock"]

        # 2. Zero ordering cost & missing holding cost -> EOQ safely None
        p_zero = Product(
            sku="ZERO-COSTS",
            name="Zero Costs",
            unit_cost=Decimal("10.00"),
            holding_rate=Decimal("0.0000"),
            ordering_cost=Decimal("0.00"),
        )
        db.add(p_zero)
        db.flush()
        inv_zero = Inventory(
            product_id=p_zero.id,
            warehouse_id=ids["wh"],
            on_hand_qty=5,
            reserved_qty=0,
            damaged_qty=0,
            available_stock=5,
            safety_stock=10,
            lead_time_days=3,
        )
        db.add(inv_zero)
        db.flush()

        # 3. Cancelled PO excluded; Partially received PO counts only remaining; covered stock -> recommended_qty=0
        po_cancel = PurchaseOrder(
            po_number="PO-CANCELLED",
            product_id=p_zero.id,
            warehouse_id=ids["wh"],
            supplier_ref="Sup",
            ordered_qty=100,
            received_qty=0,
            status="CANCELLED",
        )
        po_partial = PurchaseOrder(
            po_number="PO-PARTIAL",
            product_id=p_zero.id,
            warehouse_id=ids["wh"],
            supplier_ref="Sup",
            ordered_qty=100,
            received_qty=20,
            status="PARTIALLY_RECEIVED",
        )
        db.add_all([po_cancel, po_partial])
        db.commit()

        res_edge = evaluate_replenishment(db, product_id=p_zero.id, warehouse_id=ids["wh"])
        assert res_edge["eoq"] is None
        assert res_edge["eoq_available"] is False
        assert res_edge["eligible_incoming_qty"] == 80  # 100 - 20; cancelled 100 excluded
        assert res_edge["basic_shortage"] == 0
        assert res_edge["recommended_qty"] == 0

    # 4. Automatic scheduler runs cleanly without auto-approving or creating POs, and respects enable/disable
    sched = ReplenishmentMonitorScheduler(interval_seconds=60)
    tick_res = sched.run_once(session_factory=Session)
    assert tick_res is not None
    assert tick_res["skipped_overlap"] is False
    assert sched.status()["run_count"] == 1

    # Disable auto-monitoring -> scheduler skips cleanly
    cfg_upd = client.put(
        "/api/replenishment/config",
        headers=_auth(tokens["op"]),
        json={
            "review_period_days": 7,
            "service_level_z": 1.65,
            "default_horizon_days": 14,
            "auto_monitor_enabled": False,
        },
    )
    assert cfg_upd.status_code == 200
    assert sched.run_once(session_factory=Session) is None
    assert client.get("/api/replenishment/monitor/status", headers=_auth(tokens["op"])).status_code == 200
