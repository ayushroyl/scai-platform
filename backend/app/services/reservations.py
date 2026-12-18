"""Transaction-safe atomic reservation and reconciliation helpers for PostgreSQL and SQLite."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.models.distributors import BackupSourcingRequest, DistributorProductInventory
from app.models.inventory import Inventory, utcnow
from app.models.orders import InventoryReservation
from app.models.reconciliation import (
    ShipmentManifest,
    ShipmentReceipt,
    ShipmentReconciliation,
)


def reserve_inventory_atomic(
    db: Session,
    *,
    inventory_id: int,
    order_item_id: int,
    quantity: int,
    idempotency_key: str,
    created_by: int | None = None,
    auto_commit: bool = True,
) -> InventoryReservation:
    """Atomically reserve warehouse stock using a conditional UPDATE to prevent overselling."""
    if quantity <= 0:
        raise ValueError("Reservation quantity must be positive")

    existing = db.scalar(
        select(InventoryReservation).where(
            InventoryReservation.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        return existing

    stmt = (
        update(Inventory)
        .where(
            Inventory.id == inventory_id,
            (Inventory.on_hand_qty - Inventory.reserved_qty - Inventory.damaged_qty)
            >= quantity,
        )
        .values(
            reserved_qty=Inventory.reserved_qty + quantity,
            available_stock=(
                Inventory.on_hand_qty
                - (Inventory.reserved_qty + quantity)
                - Inventory.damaged_qty
            ),
            updated_at=utcnow(),
        )
    )
    result = cast(CursorResult[Any], db.execute(stmt))
    if result.rowcount != 1:
        if auto_commit:
            db.rollback()
        raise ValueError("Insufficient available inventory for atomic reservation")

    reservation = InventoryReservation(
        reservation_code=f"RES-{uuid4().hex[:12].upper()}",
        inventory_id=inventory_id,
        order_item_id=order_item_id,
        reserved_qty=quantity,
        status="ACTIVE",
        idempotency_key=idempotency_key,
        created_by=created_by,
    )
    db.add(reservation)
    if auto_commit:
        db.commit()
        db.refresh(reservation)
    else:
        db.flush()
    return reservation


def reserve_distributor_stock_atomic(
    db: Session,
    *,
    distributor_inventory_id: int,
    quantity: int,
    idempotency_key: str | None = None,
    order_id: int | None = None,
    recommendation_id: str | None = None,
    quoted_unit_price: Decimal = Decimal("0.00"),
    auto_commit: bool = True,
) -> DistributorProductInventory:
    """Atomically reserve partner distributor stock with optional backup request idempotency."""
    if quantity <= 0:
        raise ValueError("Distributor reservation quantity must be positive")

    if idempotency_key is not None:
        existing_req = db.scalar(
            select(BackupSourcingRequest).where(
                BackupSourcingRequest.idempotency_key == idempotency_key
            )
        )
        if existing_req is not None:
            existing_inv = db.get(DistributorProductInventory, distributor_inventory_id)
            assert existing_inv is not None
            return existing_inv

    stmt = (
        update(DistributorProductInventory)
        .where(
            DistributorProductInventory.id == distributor_inventory_id,
            (
                DistributorProductInventory.physical_stock
                - DistributorProductInventory.reserved_stock
                - DistributorProductInventory.damaged_stock
            )
            >= quantity,
        )
        .values(
            reserved_stock=DistributorProductInventory.reserved_stock + quantity,
            available_stock=(
                DistributorProductInventory.physical_stock
                - (DistributorProductInventory.reserved_stock + quantity)
                - DistributorProductInventory.damaged_stock
            ),
            updated_at=utcnow(),
        )
    )
    result = cast(CursorResult[Any], db.execute(stmt))
    if result.rowcount != 1:
        if auto_commit:
            db.rollback()
        raise ValueError("Insufficient available distributor stock")

    if idempotency_key is not None:
        req = BackupSourcingRequest(
            request_code=f"BSR-{uuid4().hex[:12].upper()}",
            order_id=order_id,
            distributor_inventory_id=distributor_inventory_id,
            recommendation_id=recommendation_id,
            requested_qty=quantity,
            allocated_qty=quantity,
            quoted_unit_price=quoted_unit_price,
            status="RESERVED",
            idempotency_key=idempotency_key,
        )
        db.add(req)

    if auto_commit:
        db.commit()
        updated = db.get(DistributorProductInventory, distributor_inventory_id)
        assert updated is not None
        return updated
    db.flush()
    updated = db.get(DistributorProductInventory, distributor_inventory_id)
    assert updated is not None
    return updated


def record_shipment_receipt_atomic(
    db: Session,
    *,
    manifest_id: int,
    receipt_sequence: int,
    good_received_qty: int,
    damaged_received_qty: int,
    idempotency_key: str,
    finalize_missing: bool = False,
    received_by: int | None = None,
    evidence_reference: str | None = None,
    discrepancy_reason: str | None = None,
) -> ShipmentReconciliation:
    """Record a partial or final shipment receipt and update reconciliation atomically."""
    if good_received_qty < 0 or damaged_received_qty < 0:
        raise ValueError("Receipt quantities cannot be negative")

    existing_receipt = db.scalar(
        select(ShipmentReceipt).where(
            ShipmentReceipt.idempotency_key == idempotency_key
        )
    )
    if existing_receipt is not None:
        recon_existing = db.scalar(
            select(ShipmentReconciliation).where(
                ShipmentReconciliation.manifest_id == manifest_id
            )
        )
        assert recon_existing is not None
        return recon_existing

    manifest = db.get(ShipmentManifest, manifest_id)
    if manifest is None:
        raise ValueError("Shipment manifest not found")

    recon = db.scalar(
        select(ShipmentReconciliation).where(
            ShipmentReconciliation.manifest_id == manifest_id
        )
    )
    if recon is None:
        recon = ShipmentReconciliation(
            shipment_id=manifest.shipment_id,
            manifest_id=manifest.id,
            loaded_qty=manifest.loaded_qty,
            total_good_received=0,
            total_damaged_received=0,
            remaining_qty=manifest.loaded_qty,
            missing_qty=0,
            investigation_status="PARTIAL_RECEIPT_OPEN",
        )
        db.add(recon)
        db.flush()

    new_good = recon.total_good_received + good_received_qty
    new_damaged = recon.total_damaged_received + damaged_received_qty
    if new_good + new_damaged > manifest.loaded_qty:
        db.rollback()
        raise ValueError("Cumulative received quantities exceed manifest loaded_qty")

    outstanding = manifest.loaded_qty - new_good - new_damaged
    if finalize_missing:
        missing = outstanding
        remaining = 0
        status = "UNDER_INVESTIGATION" if (missing > 0 or new_damaged > 0) else "NONE"
    else:
        missing = 0
        remaining = outstanding
        status = "NONE" if (remaining == 0 and new_damaged == 0) else (
            "UNDER_INVESTIGATION" if (remaining == 0 and new_damaged > 0) else "PARTIAL_RECEIPT_OPEN"
        )

    receipt = ShipmentReceipt(
        receipt_number=f"RCPT-{uuid4().hex[:12].upper()}",
        manifest_id=manifest.id,
        receipt_sequence=receipt_sequence,
        good_received_qty=good_received_qty,
        damaged_received_qty=damaged_received_qty,
        received_by=received_by,
        evidence_reference=evidence_reference,
        idempotency_key=idempotency_key,
    )
    db.add(receipt)

    recon.total_good_received = new_good
    recon.total_damaged_received = new_damaged
    recon.remaining_qty = remaining
    recon.missing_qty = missing
    recon.investigation_status = status
    if discrepancy_reason is not None:
        recon.discrepancy_reason = discrepancy_reason
    if evidence_reference is not None:
        recon.evidence_reference = evidence_reference
    if received_by is not None:
        recon.audited_by = received_by

    db.commit()
    db.refresh(recon)
    return recon
