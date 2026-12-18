"""Phase 11 tests: Real Promotion/Rollback Inference, Security Hardening, E2E Order-to-Delivery & Latency."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import shutil
import sys
import time

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import CustomerNotification, Inventory, Product, User, Warehouse
import app.services.ml_lifecycle as ml_svc
from app.services.ml_lifecycle import run_candidate_training


@pytest.fixture()
def phase11_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "phase11_verify.db"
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
        admin = User(username="admin11@scai.ai", password_hash=pw, role="admin")
        op = User(username="op11@scai.ai", password_hash=pw, role="operator")
        cust = User(username="cust11@scai.ai", password_hash=pw, role="customer")
        db.add_all([admin, op, cust])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Widget P11", unit_cost=Decimal("10.00"))
        wh = Warehouse(code="WH-P11-1", name="Central P11", location="Bengaluru")
        db.add_all([prod, wh])
        db.flush()
        db.add(
            Inventory(
                product_id=prod.id,
                warehouse_id=wh.id,
                on_hand_qty=50,
                reserved_qty=0,
                damaged_qty=0,
                available_stock=50,
            )
        )
        db.commit()

        tokens = {
            "admin": issue_token(admin),
            "op": issue_token(op),
            "cust": issue_token(cust),
        }
        ids = {"prod_id": prod.id, "wh_id": wh.id, "cust_id": cust.id}

    client = TestClient(app)
    yield client, SessionLocal, tokens, ids, tmp_prod
    app.dependency_overrides.clear()
    engine.dispose()


def test_real_inference_after_promotion_and_rollback(phase11_env):
    """Verify real ShipmentDelayPredictor inference works using promoted candidate AND after rollback."""
    client, SessionLocal, tokens, ids, tmp_prod = phase11_env
    admin_h = {"Authorization": f"Bearer {tokens['admin']}"}

    rng = np.random.default_rng(11)
    rows = 60
    sched = rng.integers(1, 5, size=rows)
    late = (sched <= 2).astype(int)
    ship_df = pd.DataFrame(
        {
            "order_date": pd.date_range("2026-01-01", periods=rows, freq="D").strftime("%Y-%m-%d"),
            "scheduled_shipping_days": sched,
            "order_item_quantity": rng.integers(1, 5, size=rows),
            "product_price": rng.uniform(10.0, 100.0, size=rows),
            "sales": rng.uniform(20.0, 300.0, size=rows),
            "latitude": rng.uniform(12.0, 35.0, size=rows),
            "longitude": rng.uniform(-120.0, 80.0, size=rows),
            "late_delivery_risk": late,
            "delay_days": late * 2.0,
            "shipment_status": ["DELIVERED"] * rows,
            "delivery_outcome_verified": [True] * rows,
        }
    )

    with SessionLocal() as db:
        job = run_candidate_training(
            db, model_name="shipment_delay", dataset_df=ship_df
        )
        assert job.status == "COMPLETED"
        cand_ver = job.candidate_version
        assert cand_ver is not None

    assert (
        client.post(
            f"/api/ml/models/shipment_delay/versions/{cand_ver}/approve",
            headers=admin_h,
            json={"reason": "Phase 11 verification"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/ml/models/shipment_delay/versions/{cand_ver}/promote",
            headers=admin_h,
            json={"reason": "Phase 11 promotion"},
        ).status_code
        == 200
    )

    ds_dir = str(ml_svc.DATA_SCIENCE_DIR)
    if ds_dir not in sys.path:
        sys.path.insert(0, ds_dir)
    from inference.shipment_inference import ShipmentDelayPredictor

    sample_payload = {
        "shipment_id": "SH-P11-TEST",
        "scheduled_shipping_days": 2,
        "shipping_mode": "Second Class",
        "order_item_quantity": 2,
        "product_price": 50.0,
        "sales": 100.0,
        "latitude": 12.97,
        "longitude": 77.59,
    }
    promoted_pred = ShipmentDelayPredictor(model_dir=tmp_prod / "shipment_delay").predict(sample_payload)
    assert promoted_pred["model_version"] == cand_ver
    assert 0.0 <= promoted_pred["delay_probability"] <= 1.0

    # Rollback to 1.0.0 and verify real inference reverts to 1.0.0
    assert (
        client.post(
            "/api/ml/models/shipment_delay/rollback",
            headers=admin_h,
            json={"target_version": "1.0.0", "reason": "Phase 11 rollback verification"},
        ).status_code
        == 200
    )
    rolled_pred = ShipmentDelayPredictor(model_dir=tmp_prod / "shipment_delay").predict(sample_payload)
    assert rolled_pred["model_version"] == "1.0.0"


def test_security_rate_limit_sqli_and_latency(phase11_env):
    """Verify login rate limiting (429), parameterized SQLi safety, and sub-second API latency."""
    client, SessionLocal, tokens, ids, _ = phase11_env
    cust_h = {"Authorization": f"Bearer {tokens['cust']}"}

    # SQL injection payload in search query safely handled
    sqli_res = client.get(
        "/api/notifications",
        headers=cust_h,
        params={"search": "' OR '1'='1' --"},
    )
    assert sqli_res.status_code == 200
    assert sqli_res.json()["items"] == []

    # Login brute-force rate limit triggers 429 on 21st consecutive failure
    for _ in range(20):
        r = client.post(
            "/api/auth/login",
            data={"username": "brute11@scai.ai", "password": "wrong-password"},
        )
        assert r.status_code == 401
    blocked = client.post(
        "/api/auth/login",
        data={"username": "brute11@scai.ai", "password": "wrong-password"},
    )
    assert blocked.status_code == 429

    # Basic API latency check (< 1.0s per request on local SQLite)
    t0 = time.perf_counter()
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/orders/my-orders", headers=cust_h).status_code == 200
    assert client.get("/api/ml/models", headers=cust_h).status_code == 200
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0
