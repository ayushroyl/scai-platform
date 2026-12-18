"""Phase 10 E2E tests: Four-Role Integration (Customer, Distributor, Operator, Admin), RBAC & Integrity."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
import shutil

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import (
    DistributorProductInventory,
    Inventory,
    PartnerDistributor,
    Product,
    User,
    Warehouse,
)
from app.models.inventory import utcnow
import app.services.ml_lifecycle as ml_svc
from app.services.ml_lifecycle import set_adapter_reload_hook


@pytest.fixture()
def phase10_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "phase10_e2e.db"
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

    tmp_prod = tmp_path / "models"
    tmp_reg = tmp_path / "model_registry"
    shutil.copytree(ml_svc.PRODUCTION_MODELS_DIR, tmp_prod)
    monkeypatch.setattr(ml_svc, "PRODUCTION_MODELS_DIR", tmp_prod)
    monkeypatch.setattr(ml_svc, "REGISTRY_ARTIFACTS_DIR", tmp_reg)

    with SessionLocal() as db:
        pw = hasher.hash("TestPass123!")
        admin = User(username="admin10@scai.ai", password_hash=pw, role="admin")
        op = User(username="op10@scai.ai", password_hash=pw, role="operator")
        cust1 = User(username="cust10a@scai.ai", password_hash=pw, role="customer")
        cust2 = User(username="cust10b@scai.ai", password_hash=pw, role="customer")
        dist_u1 = User(username="dist10a@scai.ai", password_hash=pw, role="distributor")
        dist_u2 = User(username="dist10b@scai.ai", password_hash=pw, role="distributor")
        viewer = User(username="view10@scai.ai", password_hash=pw, role="viewer")
        db.add_all([admin, op, cust1, cust2, dist_u1, dist_u2, viewer])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Widget P10", unit_cost=Decimal("10.00"))
        wh = Warehouse(code="WH-P10-1", name="Central P10", location="Bengaluru")
        db.add_all([prod, wh])
        db.flush()

        inv = Inventory(
            product_id=prod.id,
            warehouse_id=wh.id,
            on_hand_qty=10,
            reserved_qty=0,
            damaged_qty=0,
            available_stock=10,
        )
        dist1 = PartnerDistributor(
            distributor_code="DIST-P10-A",
            name="Partner 10A",
            location="Chennai",
            owner_user_id=dist_u1.id,
            partnership_status="ACTIVE",
            reliability_score=0.95,
            last_verified_at=utcnow(),
        )
        dist2 = PartnerDistributor(
            distributor_code="DIST-P10-B",
            name="Partner 10B",
            location="Pune",
            owner_user_id=dist_u2.id,
            partnership_status="ACTIVE",
            reliability_score=0.90,
            last_verified_at=utcnow(),
        )
        db.add_all([inv, dist1, dist2])
        db.flush()

        d_inv1 = DistributorProductInventory(
            distributor_id=dist1.id,
            product_id=prod.id,
            physical_stock=20,
            reserved_stock=0,
            damaged_stock=0,
            available_stock=20,
            unit_price=Decimal("12.00"),
            lead_time_days=2,
            last_verified_at=utcnow(),
        )
        db.add(d_inv1)
        db.commit()

        tokens = {
            "admin": issue_token(admin),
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
        }

    client = TestClient(app)
    yield client, SessionLocal, tokens, ids
    set_adapter_reload_hook(None)
    app.dependency_overrides.clear()


def test_four_role_e2e_workflows_and_boundaries(phase10_env):
    """A-E: Auth, Customer, Operator, Distributor & Admin E2E backend API workflows & RBAC boundaries."""
    client, SessionLocal, tokens, ids = phase10_env
    admin_h = {"Authorization": f"Bearer {tokens['admin']}"}
    op_h = {"Authorization": f"Bearer {tokens['op']}"}
    c1_h = {"Authorization": f"Bearer {tokens['cust1']}"}
    c2_h = {"Authorization": f"Bearer {tokens['cust2']}"}
    d1_h = {"Authorization": f"Bearer {tokens['dist1']}"}
    d2_h = {"Authorization": f"Bearer {tokens['dist2']}"}
    v_h = {"Authorization": f"Bearer {tokens['viewer']}"}

    # 1. Auth & expired/invalid token
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.get("/api/auth/me", headers=c1_h).json()["role"] == "customer"

    # 2. Customer portal workflow: browse products -> place order -> view own order -> cancel -> cross-customer denied
    assert len(client.get("/api/products", headers=c1_h).json()) >= 1
    ord_res = client.post(
        "/api/orders",
        headers=c1_h,
        json={
            "warehouse_id": ids["wh_id"],
            "idempotency_key": "p10-ord-1",
            "items": [{"product_id": ids["prod_id"], "quantity": 12}],
        },
    )
    assert ord_res.status_code == 201
    order_id = ord_res.json()["id"]
    assert ord_res.json()["total_allocated_qty"] == 10
    assert ord_res.json()["total_shortage_qty"] == 2
    assert len(client.get("/api/orders/my-orders", headers=c1_h).json()) == 1
    assert client.get(f"/api/orders/{order_id}", headers=c2_h).status_code == 403

    # 3. Operator creates sourcing request -> Distributor 1 updates stock & accepts -> Distributor 2 isolated
    bsr = client.post(
        "/api/sourcing-requests",
        headers=op_h,
        json={
            "order_id": order_id,
            "distributor_inventory_id": ids["d_inv1_id"],
            "requested_qty": 2,
            "idempotency_key": "p10-bsr-1",
        },
    )
    assert bsr.status_code == 201
    req_id = bsr.json()["id"]
    assert client.post(f"/api/sourcing-requests/{req_id}/approve", headers=op_h).status_code == 200

    assert client.get("/api/distributor/me", headers=d1_h).json()["id"] == ids["dist1_id"]
    assert client.put(
        "/api/distributor/me/inventory",
        headers=d1_h,
        json={"product_id": ids["prod_id"], "physical_stock": 25, "damaged_stock": 0, "lead_time_days": 2},
    ).status_code == 200
    assert client.post(
        f"/api/distributor/me/sourcing-requests/{req_id}/accept",
        headers=d2_h,
        json={"accepted_qty": 2},
    ).status_code == 403
    assert client.post(
        f"/api/distributor/me/sourcing-requests/{req_id}/accept",
        headers=d1_h,
        json={"accepted_qty": 2},
    ).status_code == 200

    # 4. Operator operational dashboards accessible; viewer write blocked; operator ML promote blocked
    assert client.get("/api/reconciliation/overview", headers=op_h).status_code == 200
    assert client.get("/api/disruptions/incidents/overview", headers=op_h).status_code == 200
    assert client.get("/api/notifications/operations", headers=op_h).status_code == 200
    assert client.get("/api/reconciliation/overview", headers=v_h).status_code == 403
    assert client.post("/api/ml/training/demand_forecasting/start", headers=op_h).status_code == 403

    # 5. Admin ML lifecycle: train -> approve -> promote -> rollback
    set_adapter_reload_hook(lambda _n, _d: None)
    job_res = client.post("/api/ml/training/demand_forecasting/start", headers=admin_h)
    assert job_res.status_code == 201
    cand_ver = job_res.json()["candidate_version"]
    assert (
        client.post(
            f"/api/ml/models/demand_forecasting/versions/{cand_ver}/approve",
            headers=admin_h,
            json={"reason": "E2E approval"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/ml/models/demand_forecasting/versions/{cand_ver}/promote",
            headers=admin_h,
            json={"reason": "E2E promote"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/ml/models/demand_forecasting/rollback",
            headers=admin_h,
            json={"target_version": "1.0.0", "reason": "E2E rollback"},
        ).status_code
        == 200
    )


def test_e2e_concurrent_inventory_reservation_safety(phase10_env):
    """H: Simultaneous customer orders never oversell 10 available units."""
    client, _, tokens, ids = phase10_env
    c1_h = {"Authorization": f"Bearer {tokens['cust1']}"}
    c2_h = {"Authorization": f"Bearer {tokens['cust2']}"}

    def _order(headers, idx: int):
        return client.post(
            "/api/orders",
            headers=headers,
            json={
                "warehouse_id": ids["wh_id"],
                "idempotency_key": f"p10-conc-{idx}",
                "items": [{"product_id": ids["prod_id"], "quantity": 8}],
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_order, c1_h, 1)
        f2 = pool.submit(_order, c2_h, 2)
        r1, r2 = f1.result(), f2.result()

    assert r1.status_code == 201 and r2.status_code == 201
    assert (r1.json()["total_allocated_qty"] + r2.json()["total_allocated_qty"]) <= 10
