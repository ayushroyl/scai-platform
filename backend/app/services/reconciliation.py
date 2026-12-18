"""Intelligent Shipment Reconciliation, Dispatch Manifest & Goods Receipt Service."""

from __future__ import annotations

import threading
from typing import Any, cast
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.disruptions import DisruptionEvent, RecoveryExecutionRecord
from app.models.inventory import Inventory, InventoryTransaction, utcnow
from app.services.notifications import emit_notification, emit_to_operators
from app.models.orders import CustomerOrder
from app.models.product import Product
from app.models.reconciliation import (
    ShipmentManifest,
    ShipmentManifestLine,
    ShipmentReceipt,
    ShipmentReconciliation,
)
from app.models.shipment import Shipment
from app.models.user import User
from app.models.warehouse import Warehouse

_RECEIPT_LOCK = threading.Lock()


def create_dispatch_manifest(
    db: Session,
    *,
    shipment_id: int,
    loaded_qty: int | None = None,
    expected_qty: int = 0,
    product_id: int | None = None,
    warehouse_id: int | None = None,
    order_id: int | None = None,
    distributor_id: int | None = None,
    purchase_order_id: int | None = None,
    unit: str = "units",
    batch_lot_number: str | None = None,
    dispatch_location: str | None = None,
    carrier_ref: str | None = None,
    evidence_reference: str | None = None,
    notes: str | None = None,
    lines: list[dict[str, Any]] | None = None,
    allow_excess_override: bool = False,
    idempotency_key: str | None = None,
    actor: User | None = None,
) -> ShipmentManifest:
    """Create an immutable finalized dispatch manifest and initial reconciliation record."""
    if idempotency_key:
        existing = db.scalar(
            select(ShipmentManifest).where(
                ShipmentManifest.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            return existing

    shipment = db.get(Shipment, shipment_id)
    if shipment is None:
        raise HTTPException(404, f"Shipment {shipment_id} not found")

    if db.scalar(select(ShipmentManifest).where(ShipmentManifest.shipment_id == shipment_id)) is not None:
        raise HTTPException(409, "Dispatch manifest already exists for this shipment")

    total_loaded = loaded_qty or 0
    total_expected = expected_qty
    if lines:
        total_loaded = sum(int(ln["loaded_qty"]) for ln in lines)
        if total_expected == 0:
            total_expected = sum(int(ln.get("expected_qty", 0)) for ln in lines)
    if total_loaded <= 0:
        raise HTTPException(400, "loaded_qty must be positive")
    if total_expected > 0 and total_loaded > total_expected and not allow_excess_override:
        raise HTTPException(
            400,
            f"Loaded quantity ({total_loaded}) exceeds expected quantity ({total_expected}) without explicit override",
        )

    manifest = ShipmentManifest(
        manifest_number=f"MAN-{uuid4().hex[:10].upper()}",
        shipment_id=shipment_id,
        order_id=order_id or shipment.order_id,
        product_id=product_id,
        warehouse_id=warehouse_id or shipment.origin_warehouse_id,
        distributor_id=distributor_id,
        purchase_order_id=purchase_order_id,
        expected_qty=total_expected,
        loaded_qty=total_loaded,
        unit=unit,
        batch_lot_number=batch_lot_number,
        dispatch_location=dispatch_location or shipment.origin,
        carrier_ref=carrier_ref or shipment.carrier_id,
        verification_status="FINALIZED",
        is_finalized=True,
        evidence_reference=evidence_reference,
        idempotency_key=idempotency_key or f"man-{uuid4().hex[:12]}",
        dispatched_by=actor.id if actor else None,
        notes=notes,
    )
    db.add(manifest)
    db.flush()

    if lines:
        for ln in lines:
            pid = int(ln["product_id"])
            if db.get(Product, pid) is None:
                raise HTTPException(404, f"Product {pid} not found")
            db.add(
                ShipmentManifestLine(
                    manifest_id=manifest.id,
                    product_id=pid,
                    expected_qty=int(ln.get("expected_qty", 0)),
                    loaded_qty=int(ln["loaded_qty"]),
                    unit=ln.get("unit", unit),
                    batch_lot_number=ln.get("batch_lot_number"),
                )
            )

    recon = ShipmentReconciliation(
        shipment_id=shipment_id,
        manifest_id=manifest.id,
        loaded_qty=total_loaded,
        total_good_received=0,
        total_damaged_received=0,
        remaining_qty=total_loaded,
        missing_qty=0,
        investigation_status="DISPATCHED",
    )
    db.add(recon)
    shipment.loaded_qty = total_loaded
    db.commit()
    db.refresh(manifest)
    return manifest


def record_goods_receipt(
    db: Session,
    *,
    manifest_id: int,
    good_received_qty: int,
    damaged_received_qty: int = 0,
    rejected_qty: int = 0,
    idempotency_key: str,
    finalize_reconciliation: bool = False,
    product_id: int | None = None,
    receiving_warehouse_id: int | None = None,
    batch_lot_number: str | None = None,
    evidence_reference: str | None = None,
    discrepancy_reason: str | None = None,
    remarks: str | None = None,
    actor: User | None = None,
) -> tuple[ShipmentReceipt, ShipmentReconciliation]:
    """Record a verified partial or final goods receipt and update usable inventory atomically."""
    if good_received_qty < 0 or damaged_received_qty < 0 or rejected_qty < 0:
        raise HTTPException(400, "Receipt quantities cannot be negative")
    if (good_received_qty + damaged_received_qty) == 0 and not finalize_reconciliation:
        raise HTTPException(400, "Receipt must record positive good or damaged quantity unless finalizing")

    with _RECEIPT_LOCK:
        existing_rcpt = db.scalar(
            select(ShipmentReceipt).where(
                ShipmentReceipt.idempotency_key == idempotency_key
            )
        )
        if existing_rcpt is not None:
            recon_ex = db.scalar(
                select(ShipmentReconciliation).where(
                    ShipmentReconciliation.manifest_id == manifest_id
                )
            )
            assert recon_ex is not None
            return existing_rcpt, recon_ex

        manifest = db.get(ShipmentManifest, manifest_id)
        if manifest is None:
            raise HTTPException(404, "Shipment manifest not found")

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

        # Conditional UPDATE guarantees cumulative good + damaged never exceeds loaded_qty
        # and keeps ck_recon_balance satisfied within the single UPDATE statement.
        new_outstanding = (
            ShipmentReconciliation.loaded_qty
            - ShipmentReconciliation.total_good_received
            - ShipmentReconciliation.total_damaged_received
            - good_received_qty
            - damaged_received_qty
        )
        upd = cast(
            CursorResult[Any],
            db.execute(
                update(ShipmentReconciliation)
                .where(
                    ShipmentReconciliation.id == recon.id,
                    (
                        ShipmentReconciliation.total_good_received
                        + ShipmentReconciliation.total_damaged_received
                        + good_received_qty
                        + damaged_received_qty
                    )
                    <= ShipmentReconciliation.loaded_qty,
                )
                .values(
                    total_good_received=ShipmentReconciliation.total_good_received + good_received_qty,
                    total_damaged_received=ShipmentReconciliation.total_damaged_received + damaged_received_qty,
                    remaining_qty=0 if finalize_reconciliation else new_outstanding,
                    missing_qty=new_outstanding if finalize_reconciliation else 0,
                    updated_at=utcnow(),
                )
            ),
        )
        if upd.rowcount != 1:
            db.rollback()
            raise HTTPException(
                409, "Cumulative good + damaged quantity exceeds manifest loaded_qty"
            )

        db.refresh(recon)
        outstanding = recon.loaded_qty - recon.total_good_received - recon.total_damaged_received
        if finalize_reconciliation:
            recon.missing_qty = outstanding
            recon.remaining_qty = 0
            if recon.missing_qty > 0 or recon.total_damaged_received > 0:
                recon.investigation_status = "DISCREPANCY_DETECTED"
                recon.discrepancy_type = (
                    "Missing and damaged goods"
                    if recon.missing_qty > 0 and recon.total_damaged_received > 0
                    else ("Missing goods" if recon.missing_qty > 0 else "Damaged goods")
                )
                recon.severity_level = "HIGH" if recon.missing_qty > 0 else "MEDIUM"
            else:
                recon.investigation_status = "FULLY_RECEIVED"
        else:
            recon.missing_qty = 0
            recon.remaining_qty = outstanding
            if outstanding == 0:
                if recon.total_damaged_received > 0:
                    recon.investigation_status = "DISCREPANCY_DETECTED"
                    recon.discrepancy_type = "Damaged goods"
                    recon.severity_level = "MEDIUM"
                else:
                    recon.investigation_status = "FULLY_RECEIVED"
            else:
                recon.investigation_status = "PARTIALLY_RECEIVED"

        if discrepancy_reason:
            recon.discrepancy_reason = discrepancy_reason
        if evidence_reference:
            recon.evidence_reference = evidence_reference
        if actor:
            recon.audited_by = actor.id

        # Link active DisruptionEvent if any exists for this shipment
        linked_disr = db.scalar(
            select(DisruptionEvent).where(
                DisruptionEvent.shipment_id == manifest.shipment_id,
                DisruptionEvent.lifecycle_status.notin_(("CLOSED", "REJECTED")),
            )
        )
        if linked_disr is not None:
            recon.disruption_id = linked_disr.id

        next_seq = (
            len(
                db.scalars(
                    select(ShipmentReceipt).where(ShipmentReceipt.manifest_id == manifest.id)
                ).all()
            )
            + 1
        )
        target_pid = product_id or manifest.product_id
        target_wh = receiving_warehouse_id or manifest.warehouse_id

        rcpt = ShipmentReceipt(
            receipt_number=f"RCPT-{uuid4().hex[:10].upper()}",
            manifest_id=manifest.id,
            shipment_id=manifest.shipment_id,
            product_id=target_pid,
            receiving_warehouse_id=target_wh,
            receipt_sequence=next_seq,
            good_received_qty=good_received_qty,
            damaged_received_qty=damaged_received_qty,
            rejected_qty=rejected_qty,
            batch_lot_number=batch_lot_number,
            verification_status="VERIFIED",
            received_by=actor.id if actor else None,
            evidence_reference=evidence_reference,
            idempotency_key=idempotency_key,
            remarks=remarks,
        )
        db.add(rcpt)
        db.flush()

        # Credit ONLY verified good_received_qty to usable available_stock
        if target_pid is not None and target_wh is not None and (good_received_qty > 0 or damaged_received_qty > 0):
            inv = db.scalar(
                select(Inventory).where(
                    Inventory.product_id == target_pid,
                    Inventory.warehouse_id == target_wh,
                )
            )
            if inv is not None:
                total_phys = good_received_qty + damaged_received_qty
                db.execute(
                    update(Inventory)
                    .where(Inventory.id == inv.id)
                    .values(
                        on_hand_qty=Inventory.on_hand_qty + total_phys,
                        damaged_qty=Inventory.damaged_qty + damaged_received_qty,
                        available_stock=Inventory.available_stock + good_received_qty,
                        incoming_qty=max(0, inv.incoming_qty - total_phys),
                        updated_at=utcnow(),
                    )
                )
                if good_received_qty > 0:
                    db.add(
                        InventoryTransaction(
                            inventory_id=inv.id,
                            shipment_id=None,  # Keep None so multiple receipt checkpoints do not violate uq_shipment_transaction
                            transaction_type="IN",
                            quantity=good_received_qty,
                            reason=f"Verified receipt {rcpt.receipt_number} (manifest {manifest.manifest_number})",
                            created_by=actor.id if actor else 1,
                        )
                    )

        # Persist customer & operator notifications if discrepancy detected
        if recon.investigation_status == "DISCREPANCY_DETECTED":
            msg = (
                f"Shipment receipt {rcpt.receipt_number} recorded {recon.total_good_received} good, "
                f"{recon.total_damaged_received} damaged, and {recon.missing_qty} missing units."
            )
            ev_type = (
                "RECONCILIATION_GOODS_MISSING"
                if recon.missing_qty > 0
                else "RECONCILIATION_CARGO_DAMAGED"
            )
            emit_to_operators(
                db,
                event_type=ev_type,
                title="Shipment Reconciliation Discrepancy Detected",
                message=msg,
                base_idempotency_key=f"recon:{recon.id}:{rcpt.id}:{ev_type}",
                shipment_id=manifest.shipment_id,
                order_id=manifest.order_id,
                disruption_id=recon.disruption_id,
                related_entity_type="ShipmentReconciliation",
                related_entity_id=recon.id,
                action_url="/reconciliation",
            )
            if manifest.order_id is not None:
                ord_obj = db.get(CustomerOrder, manifest.order_id)
                if ord_obj is not None and ord_obj.customer_user_id is not None:
                    emit_notification(
                        db,
                        recipient_user_id=ord_obj.customer_user_id,
                        recipient_role="customer",
                        event_type="RECONCILIATION_DISCREPANCY",
                        category="SHIPMENT",
                        title="Shipment Receipt Discrepancy Detected",
                        message=msg,
                        idempotency_key=f"recon-cust:{recon.id}:{rcpt.id}",
                        order_id=ord_obj.id,
                        shipment_id=manifest.shipment_id,
                        related_entity_type="CustomerOrder",
                        related_entity_id=ord_obj.id,
                        action_url="/orders",
                    )

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing_rcpt = db.scalar(
                select(ShipmentReceipt).where(
                    ShipmentReceipt.idempotency_key == idempotency_key
                )
            )
            if existing_rcpt is not None:
                recon_ex = db.scalar(
                    select(ShipmentReconciliation).where(
                        ShipmentReconciliation.manifest_id == manifest_id
                    )
                )
                assert recon_ex is not None
                return existing_rcpt, recon_ex
            raise

        db.refresh(rcpt)
        db.refresh(recon)
        return rcpt, recon


def reverse_or_correct_receipt(
    db: Session,
    *,
    receipt_id: int,
    reason: str,
    actor: User,
) -> ShipmentReconciliation:
    """Reverse a verified receipt via audited compensating inventory transaction without deleting history."""
    rcpt = db.get(ShipmentReceipt, receipt_id)
    if rcpt is None:
        raise HTTPException(404, "Shipment receipt not found")
    if rcpt.verification_status == "REVERSED":
        raise HTTPException(409, "Receipt has already been reversed")

    recon = db.scalar(
        select(ShipmentReconciliation).where(
            ShipmentReconciliation.manifest_id == rcpt.manifest_id
        )
    )
    if recon is None:
        raise HTTPException(404, "Reconciliation record not found")

    # Deduct previously credited good & damaged stock via compensating transaction
    if rcpt.product_id is not None and rcpt.receiving_warehouse_id is not None:
        inv = db.scalar(
            select(Inventory).where(
                Inventory.product_id == rcpt.product_id,
                Inventory.warehouse_id == rcpt.receiving_warehouse_id,
            )
        )
        if inv is not None:
            if inv.available_stock < rcpt.good_received_qty:
                raise HTTPException(
                    409, "Cannot reverse receipt: credited stock has already been reserved or consumed"
                )
            total_phys = rcpt.good_received_qty + rcpt.damaged_received_qty
            db.execute(
                update(Inventory)
                .where(Inventory.id == inv.id)
                .values(
                    on_hand_qty=max(0, inv.on_hand_qty - total_phys),
                    damaged_qty=max(0, inv.damaged_qty - rcpt.damaged_received_qty),
                    available_stock=max(0, inv.available_stock - rcpt.good_received_qty),
                    updated_at=utcnow(),
                )
            )
            if rcpt.good_received_qty > 0:
                db.add(
                    InventoryTransaction(
                        inventory_id=inv.id,
                        shipment_id=None,
                        transaction_type="OUT",
                        quantity=rcpt.good_received_qty,
                        reason=f"Compensating reversal of {rcpt.receipt_number}: {reason}",
                        created_by=actor.id,
                    )
                )

    rcpt.verification_status = "REVERSED"
    rcpt.remarks = f"{rcpt.remarks + ' | ' if rcpt.remarks else ''}Reversed by {actor.username}: {reason}"

    recon.total_good_received = max(0, recon.total_good_received - rcpt.good_received_qty)
    recon.total_damaged_received = max(0, recon.total_damaged_received - rcpt.damaged_received_qty)
    recon.remaining_qty = recon.loaded_qty - recon.total_good_received - recon.total_damaged_received
    recon.missing_qty = 0
    recon.investigation_status = "PARTIALLY_RECEIVED" if recon.total_good_received > 0 else "DISPATCHED"
    recon.audited_by = actor.id

    db.commit()
    db.refresh(recon)
    return recon


def update_discrepancy_investigation(
    db: Session,
    *,
    recon_id: int,
    investigation_status: str,
    actor: User,
    assigned_operator_id: int | None = None,
    root_cause: str | None = None,
    investigation_notes: str | None = None,
    evidence_reference: str | None = None,
) -> ShipmentReconciliation:
    recon = db.get(ShipmentReconciliation, recon_id)
    if recon is None:
        raise HTTPException(404, "Reconciliation record not found")
    recon.investigation_status = investigation_status
    if assigned_operator_id is not None:
        recon.assigned_operator_id = assigned_operator_id
    if root_cause is not None:
        recon.root_cause = root_cause
    if investigation_notes is not None:
        recon.investigation_notes = investigation_notes
    if evidence_reference is not None:
        recon.evidence_reference = evidence_reference
    recon.audited_by = actor.id
    db.commit()
    db.refresh(recon)
    return recon
