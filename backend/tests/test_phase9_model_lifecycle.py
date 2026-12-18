"""Phase 9 tests: ML Model Lifecycle, Training Validation, PSI Drift, Scheduler, Approval, Promotion & Rollback."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.security import hasher, issue_token
from app.db.database import Base, get_db
from app.main import app
from app.models import (
    Inventory,
    ModelPromotionRecord,
    ModelRegistry,
    ModelVersion,
    Product,
    TrainingJob,
    User,
    Warehouse,
)
import app.services.ml_lifecycle as ml_svc
from app.services.ml_lifecycle import (
    evaluate_model_drift,
    run_candidate_training,
    set_adapter_reload_hook,
    validate_training_dataset,
)
from app.services.training_scheduler import IdleTrainingScheduler


@pytest.fixture()
def phase9_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "phase9_test.db"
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

    # Copy production baseline artifacts into tmp_path so tests never mutate repo model binaries
    tmp_prod = tmp_path / "models"
    tmp_reg = tmp_path / "model_registry"
    shutil.copytree(ml_svc.PRODUCTION_MODELS_DIR, tmp_prod)
    monkeypatch.setattr(ml_svc, "PRODUCTION_MODELS_DIR", tmp_prod)
    monkeypatch.setattr(ml_svc, "REGISTRY_ARTIFACTS_DIR", tmp_reg)

    with SessionLocal() as db:
        pw = hasher.hash("TestPass123!")
        admin = User(username="admin9@scai.ai", password_hash=pw, role="admin")
        op = User(username="op9@scai.ai", password_hash=pw, role="operator")
        cust = User(username="cust9@scai.ai", password_hash=pw, role="customer")
        viewer = User(username="view9@scai.ai", password_hash=pw, role="viewer")
        db.add_all([admin, op, cust, viewer])
        db.flush()

        prod = Product(sku="FOODS_1_001", name="Widget P9", unit_cost=Decimal("10.00"))
        wh = Warehouse(code="WH-P9-1", name="Central P9", location="Bengaluru")
        db.add_all([prod, wh])
        db.flush()
        db.add(
            Inventory(
                product_id=prod.id,
                warehouse_id=wh.id,
                on_hand_qty=10,
                reserved_qty=0,
                damaged_qty=0,
                available_stock=10,
            )
        )
        db.commit()

        tokens = {
            "admin": issue_token(admin),
            "op": issue_token(op),
            "cust": issue_token(cust),
            "viewer": issue_token(viewer),
        }
        ids = {
            "admin_id": admin.id,
            "op_id": op.id,
            "prod_id": prod.id,
            "wh_id": wh.id,
        }

    client = TestClient(app)
    yield client, SessionLocal, tokens, ids
    set_adapter_reload_hook(None)
    app.dependency_overrides.clear()


def _sample_demand_df(rows: int = 60, *, synthetic: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    dates = pd.date_range("2026-01-01", periods=rows, freq="D").strftime("%Y-%m-%d")
    lag1 = rng.uniform(1.0, 5.0, size=rows)
    sales = np.maximum(0.0, lag1 + rng.normal(0.0, 0.2, size=rows))
    return pd.DataFrame(
        {
            "date": dates,
            "sales": sales,
            "lag_1": lag1,
            "rolling_mean_7": lag1,
            "on_hand_qty": rng.integers(10, 50, size=rows),
            "promo_flag": rng.integers(0, 2, size=rows),
            "holiday_flag": np.zeros(rows, dtype=int),
            "is_synthetic": np.full(rows, synthetic, dtype=bool),
        }
    )


def _sample_shipment_df(rows: int = 60) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    dates = pd.date_range("2026-01-01", periods=rows, freq="D").strftime("%Y-%m-%d")
    sched = rng.integers(1, 5, size=rows)
    late = (sched <= 2).astype(int)
    return pd.DataFrame(
        {
            "order_date": dates,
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


def test_training_validation_leakage_and_insufficient_data(phase9_env):
    """A: Data validation rejects non-retrainable models, leakage columns, and skips insufficient data."""
    client, SessionLocal, tokens, ids = phase9_env
    admin_h = {"Authorization": f"Bearer {tokens['admin']}"}

    # Deterministic model excluded from retraining
    res = client.post("/api/ml/training/supplier_reliability/start", headers=admin_h)
    assert res.status_code == 400

    # Shipment leakage column rejected
    bad_ship = _sample_shipment_df(40)
    bad_ship["Days for shipping (real)"] = 3
    with pytest.raises(Exception):
        validate_training_dataset("shipment_delay", bad_ship)

    # Insufficient data -> SKIPPED_INSUFFICIENT_DATA
    small_df = _sample_demand_df(10)
    with SessionLocal() as db:
        job = run_candidate_training(
            db, model_name="demand_forecasting", dataset_df=small_df, min_samples=30
        )
        assert job.status == "SKIPPED_INSUFFICIENT_DATA"

    # Valid shipment dataset trains and records provenance
    with SessionLocal() as db:
        job_s = run_candidate_training(
            db, model_name="shipment_delay", dataset_df=_sample_shipment_df(60)
        )
        assert job_s.status == "COMPLETED"
        assert job_s.candidate_version is not None


def test_idle_scheduler_window_thresholds_and_postponement(phase9_env):
    """B: Idle-time scheduler respects window, CPU/RAM thresholds, min idle, and resumes when clear."""
    client, SessionLocal, tokens, ids = phase9_env

    # Outside window (12:00 UTC when window is 00:00-04:00) -> postponed
    sched_outside = IdleTrainingScheduler(
        resource_probe=lambda: (15.0, 40.0),
        now_provider=lambda: datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc),
    )
    r1 = sched_outside.run_once(SessionLocal, idle_seconds_override=900.0, models_to_check=("demand_forecasting",))
    assert r1["postponed"] is True and "Outside configured training window" in r1["reason"]

    # Inside window (02:00 UTC) but CPU high (85% >= 40%) -> postponed
    sched_cpu = IdleTrainingScheduler(
        resource_probe=lambda: (85.0, 40.0),
        now_provider=lambda: datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc),
    )
    r2 = sched_cpu.run_once(SessionLocal, idle_seconds_override=900.0, models_to_check=("demand_forecasting",))
    assert r2["postponed"] is True and "CPU usage" in r2["reason"]

    # Inside window, low CPU/RAM, but insufficient idle -> postponed
    r3 = sched_outside.__class__(
        resource_probe=lambda: (15.0, 40.0),
        now_provider=lambda: datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc),
    ).run_once(SessionLocal, idle_seconds_override=60.0, models_to_check=("demand_forecasting",))
    assert r3["postponed"] is True and "idle duration" in r3["reason"]

    # All clear -> starts and completes cleanly, then graceful stop
    sched_ok = IdleTrainingScheduler(
        resource_probe=lambda: (15.0, 40.0),
        now_provider=lambda: datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc),
    )
    r4 = sched_ok.run_once(SessionLocal, idle_seconds_override=900.0, models_to_check=("demand_forecasting",))
    assert r4["started"] is True
    sched_ok.start()
    assert sched_ok.is_running is True
    sched_ok.stop()
    assert sched_ok.is_running is False


def test_drift_approval_promotion_rollback_and_rbac(phase9_env):
    """C, D, E & F: PSI drift, admin-only approval/promotion, checksum guard, adapter reload, and rollback."""
    client, SessionLocal, tokens, ids = phase9_env
    admin_h = {"Authorization": f"Bearer {tokens['admin']}"}
    op_h = {"Authorization": f"Bearer {tokens['op']}"}
    v_h = {"Authorization": f"Bearer {tokens['viewer']}"}

    # PSI drift evaluation
    with SessionLocal() as db:
        rng = np.random.default_rng(1)
        drift = evaluate_model_drift(
            db,
            model_name="demand_forecasting",
            baseline_samples={"sales": rng.normal(5.0, 1.0, 100).tolist()},
            recent_samples={"sales": rng.normal(12.0, 1.0, 100).tolist()},
        )
        assert drift["drift_status"] == "CRITICAL"
        assert drift["max_psi"] >= 0.25

    # Train candidate via API (admin-only)
    assert client.post("/api/ml/training/demand_forecasting/start", headers=op_h).status_code == 403
    assert client.post("/api/ml/training/demand_forecasting/start", headers=v_h).status_code == 403
    job_res = client.post("/api/ml/training/demand_forecasting/start", headers=admin_h)
    assert job_res.status_code == 201
    cand_ver = job_res.json()["candidate_version"]
    assert cand_ver is not None

    # Operator/Viewer cannot approve or promote; cannot promote unapproved candidate
    assert (
        client.post(
            f"/api/ml/models/demand_forecasting/versions/{cand_ver}/approve",
            headers=op_h,
            json={"reason": "op attempt"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/ml/models/demand_forecasting/versions/{cand_ver}/promote",
            headers=admin_h,
            json={"reason": "premature promote"},
        ).status_code
        == 409
    )

    # Admin approves and promotes; adapter reload hook called
    reloaded: list[str] = []
    set_adapter_reload_hook(lambda name, _dir: reloaded.append(name))

    app_res = client.post(
        f"/api/ml/models/demand_forecasting/versions/{cand_ver}/approve",
        headers=admin_h,
        json={"reason": "Metrics within acceptance threshold"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "APPROVED"

    prom_res = client.post(
        f"/api/ml/models/demand_forecasting/versions/{cand_ver}/promote",
        headers=admin_h,
        json={"reason": "Promote validated candidate", "expected_current_version": "1.0.0"},
    )
    assert prom_res.status_code == 200
    assert prom_res.json()["status"] == "DEPLOYED"
    assert "demand_forecasting" in reloaded

    # Rollback to 1.0.0 requires reason and restores 1.0.0
    rb_bad = client.post(
        "/api/ml/models/demand_forecasting/rollback",
        headers=admin_h,
        json={"target_version": "1.0.0", "reason": "x"},
    )
    assert rb_bad.status_code == 422

    rb_res = client.post(
        "/api/ml/models/demand_forecasting/rollback",
        headers=admin_h,
        json={"target_version": "1.0.0", "reason": "Revert to baseline 1.0.0"},
    )
    assert rb_res.status_code == 200
    assert rb_res.json()["version"] == "1.0.0"
    assert rb_res.json()["status"] == "DEPLOYED"


def test_concurrent_training_promotion_and_inventory_safety(phase9_env):
    """G: Concurrent promotion race blocked + inventory reservations never oversell during lifecycle ops."""
    client, SessionLocal, tokens, ids = phase9_env
    admin_h = {"Authorization": f"Bearer {tokens['admin']}"}
    cust_h = {"Authorization": f"Bearer {tokens['cust']}"}

    job_res = client.post("/api/ml/training/demand_forecasting/start", headers=admin_h)
    cand_ver = job_res.json()["candidate_version"]
    client.post(
        f"/api/ml/models/demand_forecasting/versions/{cand_ver}/approve",
        headers=admin_h,
        json={"reason": "Approve for concurrency test"},
    )

    def _promote():
        return client.post(
            f"/api/ml/models/demand_forecasting/versions/{cand_ver}/promote",
            headers=admin_h,
            json={"reason": "Concurrent promote", "expected_current_version": "1.0.0"},
        )

    def _order(idx: int):
        return client.post(
            "/api/orders",
            headers=cust_h,
            json={
                "warehouse_id": ids["wh_id"],
                "idempotency_key": f"ord-p9-conc-{idx}",
                "items": [{"product_id": ids["prod_id"], "quantity": 8}],
            },
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        fp1 = pool.submit(_promote)
        fp2 = pool.submit(_promote)
        fo1 = pool.submit(_order, 1)
        fo2 = pool.submit(_order, 2)
        p1, p2, o1, o2 = fp1.result(), fp2.result(), fo1.result(), fo2.result()

    assert sorted([p1.status_code, p2.status_code]) == [200, 409]
    assert o1.status_code == 201 and o2.status_code == 201
    assert (o1.json()["total_allocated_qty"] + o2.json()["total_allocated_qty"]) <= 10
