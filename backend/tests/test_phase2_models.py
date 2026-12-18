"""Phase 2 database model, constraint, reservation, and Alembic migration tests."""

from __future__ import annotations

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.database import Base
from app.models import (
    AgentWorkflowRecord,
    ApprovalDecisionRecord,
    BackupSourcingRequest,
    CustomerNotification,
    CustomerOrder,
    CustomerOrderItem,
    DisruptionEvent,
    DistributorProductInventory,
    Inventory,
    PartnerDistributor,
    Product,
    PurchaseOrder,
    RecoveryRecommendationRecord,
    Shipment,
    ShipmentManifest,
    ShipmentReceipt,
    ShipmentReconciliation,
    SupplyChainEventRecord,
    User,
    Warehouse,
)
from app.services.reservations import (
    record_shipment_receipt_atomic,
    reserve_distributor_stock_atomic,
    reserve_inventory_atomic,
)


@pytest.fixture()
def db_session(tmp_path: Path):
    db_path = tmp_path / "phase2_test.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _seed_core(db_session):
    user = User(username="cust@scai.local", password_hash="hash", role="customer")
    prod = Product(sku="SKU-P2-001", name="Test Widget", unit_cost=Decimal("12.50"))
    wh = Warehouse(code="WH-P2-01", name="Bengaluru Hub", location="Bengaluru")
    db_session.add_all([user, prod, wh])
    db_session.commit()
    inv = Inventory(
        product_id=prod.id,
        warehouse_id=wh.id,
        on_hand_qty=100,
        reserved_qty=10,
        damaged_qty=5,
        incoming_qty=25,
        available_stock=85,
        safety_stock=20,
        lead_time_days=4,
    )
    db_session.add(inv)
    db_session.commit()
    return user, prod, wh, inv


def test_phase2_order_atomic_reservation_and_idempotency(db_session) -> None:
    user, prod, wh, inv = _seed_core(db_session)
    order = CustomerOrder(
        order_number="ORD-P2-001",
        customer_user_id=user.id,
        customer_ref="CUST-001",
        warehouse_id=wh.id,
        status="CONFIRMED",
        total_amount=Decimal("500.00"),
    )
    db_session.add(order)
    db_session.flush()

    item = CustomerOrderItem(
        order_id=order.id,
        product_id=prod.id,
        ordered_qty=40,
        allocated_qty=40,
        shortage_qty=0,
        unit_price=Decimal("12.50"),
    )
    db_session.add(item)
    db_session.commit()

    # Reserve 40 from 85 available -> 45 remaining
    res1 = reserve_inventory_atomic(
        db_session,
        inventory_id=inv.id,
        order_item_id=item.id,
        quantity=40,
        idempotency_key="idem-res-001",
        created_by=user.id,
    )
    # Idempotent retry returns the same reservation without double-deducting
    res2 = reserve_inventory_atomic(
        db_session,
        inventory_id=inv.id,
        order_item_id=item.id,
        quantity=40,
        idempotency_key="idem-res-001",
        created_by=user.id,
    )
    assert res1.id == res2.id

    db_session.refresh(inv)
    assert inv.reserved_qty == 50
    assert inv.available_stock == 45

    # Attempting to reserve 50 (> 45 available) must fail cleanly without overselling
    with pytest.raises(ValueError, match="Insufficient available inventory"):
        reserve_inventory_atomic(
            db_session,
            inventory_id=inv.id,
            order_item_id=item.id,
            quantity=50,
            idempotency_key="idem-res-002",
        )
    db_session.refresh(inv)
    assert inv.reserved_qty == 50
    assert inv.available_stock == 45


def test_phase2_constraints_fk_unique_and_checks(db_session) -> None:
    user, prod, wh, _ = _seed_core(db_session)

    # CheckConstraint: invalid user role
    bad_user = User(username="bad@scai.local", password_hash="x", role="superuser")
    db_session.add(bad_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # ForeignKeyConstraint: non-existent warehouse_id
    bad_po = PurchaseOrder(
        po_number="PO-BAD-1",
        product_id=prod.id,
        warehouse_id=99999,
        supplier_ref="SUP-1",
        ordered_qty=10,
    )
    db_session.add(bad_po)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # UniqueConstraint: duplicate order_number
    o1 = CustomerOrder(order_number="ORD-UNIQ-1", customer_ref="C1", warehouse_id=wh.id)
    o2 = CustomerOrder(order_number="ORD-UNIQ-1", customer_ref="C2", warehouse_id=wh.id)
    db_session.add_all([o1, o2])
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # CheckConstraint: unconfirmed disruption cannot record confirmed damage/missing
    disr = DisruptionEvent(
        disruption_code="DISR-P2-1",
        disruption_type="Flood",
        verification_status="REPORTED",
        confirmed_damage_qty=10,
    )
    db_session.add(disr)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Valid confirmed disruption & customer notification
    disr_ok = DisruptionEvent(
        disruption_code="DISR-P2-2",
        disruption_type="Flood",
        verification_status="CONFIRMED",
        confirmed_damage_qty=10,
        evidence_reference="PHOTO-001",
    )
    notif = CustomerNotification(
        recipient_user_id=user.id,
        recipient_role="customer",
        category="ORDER_CONFIRMED",
        title="Order Received",
        message="Your order has been confirmed.",
    )
    db_session.add_all([disr_ok, notif])
    db_session.commit()
    assert disr_ok.id is not None and notif.id is not None


def test_phase2_distributor_inventory_and_backup_sourcing(db_session) -> None:
    user, prod, _, _ = _seed_core(db_session)
    dist = PartnerDistributor(
        distributor_code="DIST-P2-01",
        name="South Hub Backup",
        owner_user_id=user.id,
        location="Chennai",
        partnership_status="ACTIVE",
        reliability_score=0.95,
    )
    db_session.add(dist)
    db_session.flush()

    d_inv = DistributorProductInventory(
        distributor_id=dist.id,
        product_id=prod.id,
        physical_stock=120,
        reserved_stock=10,
        damaged_stock=10,
        available_stock=100,
        daily_capacity=80,
        emergency_capacity=50,
        unit_price=Decimal("13.25"),
        lead_time_days=2,
    )
    db_session.add(d_inv)
    db_session.commit()

    updated = reserve_distributor_stock_atomic(
        db_session,
        distributor_inventory_id=d_inv.id,
        quantity=30,
        idempotency_key="bsr-idem-1",
        quoted_unit_price=Decimal("13.25"),
    )
    assert updated.reserved_stock == 40
    assert updated.available_stock == 70

    # Idempotent retry must not double-reserve distributor stock
    updated_retry = reserve_distributor_stock_atomic(
        db_session,
        distributor_inventory_id=d_inv.id,
        quantity=30,
        idempotency_key="bsr-idem-1",
        quoted_unit_price=Decimal("13.25"),
    )
    assert updated_retry.reserved_stock == 40
    assert updated_retry.available_stock == 70

    # Over-reserving beyond 70 available fails cleanly
    with pytest.raises(ValueError, match="Insufficient available distributor stock"):
        reserve_distributor_stock_atomic(
            db_session,
            distributor_inventory_id=d_inv.id,
            quantity=75,
            idempotency_key="bsr-idem-2",
        )

    # Verify RecoveryRecommendationRecord & ApprovalDecisionRecord linkage
    evt = SupplyChainEventRecord(
        event_id="EVT-P2-1",
        event_type="SHIPMENT_DELAYED",
        source="synthetic_demo",
        is_simulated=True,
        idempotency_key="evt-p2-idem-1",
        payload_json="{}",
    )
    wf = AgentWorkflowRecord(
        workflow_id="WF-P2-1",
        event_id="EVT-P2-1",
        event_type="SHIPMENT_DELAYED",
        status="AWAITING_APPROVAL",
        dispatched_agents_json="[]",
    )
    rec = RecoveryRecommendationRecord(
        id="REC-P2-1",
        workflow_id="WF-P2-1",
        event_id="EVT-P2-1",
        strategy_id="STRAT-BACKUP",
        title="Backup Distributor Allocation",
        problem_description="Stockout at primary warehouse",
        suggested_action="Reserve 30 units from South Hub Backup",
        expected_benefit="Prevents order backorder",
        status="Approved",
    )
    dec = ApprovalDecisionRecord(
        recommendation_id="REC-P2-1",
        decision="Approved",
        decided_by_user_id=user.id,
        decided_by_username=user.username,
        decision_note="Approved in Phase 2 test",
    )
    db_session.add(evt)
    db_session.flush()
    db_session.add(wf)
    db_session.flush()
    db_session.add(rec)
    db_session.flush()
    db_session.add(dec)
    db_session.commit()
    assert rec.status == "Approved"


def test_phase2_partial_shipment_receipts_and_reconciliation(db_session) -> None:
    shipment = Shipment(
        tracking_id="SCAI-RECON-001",
        product_name="Test Widget",
        quantity=1000,
        origin="Bengaluru",
        destination="Mumbai",
        current_location="Pune",
        status="IN_TRANSIT",
        loaded_qty=1000,
    )
    db_session.add(shipment)
    db_session.flush()

    manifest = ShipmentManifest(
        manifest_number="MAN-001",
        shipment_id=shipment.id,
        loaded_qty=1000,
    )
    db_session.add(manifest)
    db_session.flush()

    # Atomic partial receipt workflow: 1000 loaded -> 400 -> 300 -> 200 good + 50 damaged -> 50 missing
    recon1 = record_shipment_receipt_atomic(
        db_session,
        manifest_id=manifest.id,
        receipt_sequence=1,
        good_received_qty=400,
        damaged_received_qty=0,
        idempotency_key="rcpt-idem-1",
    )
    assert recon1.remaining_qty == 600
    assert recon1.missing_qty == 0
    assert recon1.investigation_status == "PARTIAL_RECEIPT_OPEN"

    # Duplicate receipt with same idempotency_key is ignored safely
    recon1_dup = record_shipment_receipt_atomic(
        db_session,
        manifest_id=manifest.id,
        receipt_sequence=1,
        good_received_qty=400,
        damaged_received_qty=0,
        idempotency_key="rcpt-idem-1",
    )
    assert recon1_dup.total_good_received == 400

    recon2 = record_shipment_receipt_atomic(
        db_session,
        manifest_id=manifest.id,
        receipt_sequence=2,
        good_received_qty=300,
        damaged_received_qty=0,
        idempotency_key="rcpt-idem-2",
    )
    assert recon2.total_good_received == 700
    assert recon2.remaining_qty == 300

    recon3 = record_shipment_receipt_atomic(
        db_session,
        manifest_id=manifest.id,
        receipt_sequence=3,
        good_received_qty=200,
        damaged_received_qty=50,
        idempotency_key="rcpt-idem-3",
        finalize_missing=True,
        evidence_reference="POD-001",
    )
    assert recon3.total_good_received == 900
    assert recon3.total_damaged_received == 50
    assert recon3.remaining_qty == 0
    assert recon3.missing_qty == 50
    assert recon3.investigation_status == "UNDER_INVESTIGATION"

    # Exceeding loaded_qty must fail cleanly
    with pytest.raises(ValueError, match="exceed manifest loaded_qty"):
        record_shipment_receipt_atomic(
            db_session,
            manifest_id=manifest.id,
            receipt_sequence=4,
            good_received_qty=100,
            damaged_received_qty=0,
            idempotency_key="rcpt-idem-4",
        )


def test_alembic_fresh_database_upgrade_head(tmp_path: Path) -> None:
    fresh_db = tmp_path / "fresh_alembic.db"
    backend_dir = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{fresh_db}"
    alembic_exe = Path(sys.executable).with_name("alembic.exe")
    cmd = [str(alembic_exe), "upgrade", "head"] if alembic_exe.exists() else [sys.executable, "-m", "alembic", "upgrade", "head"]
    proc = subprocess.run(cmd, cwd=str(backend_dir), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Alembic upgrade failed: {proc.stderr}\n{proc.stdout}"

    engine = create_engine(f"sqlite:///{fresh_db}")
    tables = set(inspect(engine).get_table_names())
    engine.dispose()

    expected = {
        "users",
        "products",
        "warehouses",
        "inventory",
        "shipments",
        "customer_orders",
        "customer_order_items",
        "inventory_reservations",
        "purchase_orders",
        "partner_distributors",
        "distributor_product_inventories",
        "backup_sourcing_requests",
        "shipment_manifests",
        "shipment_receipts",
        "shipment_reconciliations",
        "disruption_events",
        "customer_notifications",
    }
    assert expected.issubset(tables)
