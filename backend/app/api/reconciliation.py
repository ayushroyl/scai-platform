"""Shipment Reconciliation, Dispatch Manifests, and Goods Receipt FastAPI endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import writer
from app.db.database import get_db
from app.models.reconciliation import (
    ShipmentManifest,
    ShipmentManifestLine,
    ShipmentReceipt,
    ShipmentReconciliation,
)
from app.models.user import User
from app.services.reconciliation import (
    create_dispatch_manifest,
    record_goods_receipt,
    reverse_or_correct_receipt,
    update_discrepancy_investigation,
)

router = APIRouter(
    prefix="/api/reconciliation",
    tags=["Shipment Reconciliation & Goods Receipt"],
)


class ManifestLineIn(BaseModel):
    product_id: int
    expected_qty: int = Field(default=0, ge=0)
    loaded_qty: int = Field(gt=0)
    unit: str = Field(default="units", max_length=30)
    batch_lot_number: str | None = Field(default=None, max_length=80)


class CreateManifestBody(BaseModel):
    shipment_id: int
    loaded_qty: int | None = Field(default=None, gt=0)
    expected_qty: int = Field(default=0, ge=0)
    product_id: int | None = None
    warehouse_id: int | None = None
    order_id: int | None = None
    distributor_id: int | None = None
    purchase_order_id: int | None = None
    unit: str = Field(default="units", max_length=30)
    batch_lot_number: str | None = Field(default=None, max_length=80)
    dispatch_location: str | None = Field(default=None, max_length=200)
    carrier_ref: str | None = Field(default=None, max_length=100)
    evidence_reference: str | None = Field(default=None, max_length=255)
    notes: str | None = None
    lines: list[ManifestLineIn] | None = None
    allow_excess_override: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class RecordReceiptBody(BaseModel):
    manifest_id: int
    good_received_qty: int = Field(ge=0)
    damaged_received_qty: int = Field(default=0, ge=0)
    rejected_qty: int = Field(default=0, ge=0)
    idempotency_key: str = Field(min_length=4, max_length=128)
    finalize_reconciliation: bool = False
    product_id: int | None = None
    receiving_warehouse_id: int | None = None
    batch_lot_number: str | None = Field(default=None, max_length=80)
    evidence_reference: str | None = Field(default=None, max_length=255)
    discrepancy_reason: str | None = None
    remarks: str | None = None


class ReverseReceiptBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class InvestigateDiscrepancyBody(BaseModel):
    investigation_status: str
    assigned_operator_id: int | None = None
    root_cause: str | None = Field(default=None, max_length=100)
    investigation_notes: str | None = None
    evidence_reference: str | None = Field(default=None, max_length=255)


def _serialize_line(line: ShipmentManifestLine) -> dict[str, Any]:
    return {
        "id": line.id,
        "manifest_id": line.manifest_id,
        "product_id": line.product_id,
        "expected_qty": line.expected_qty,
        "loaded_qty": line.loaded_qty,
        "unit": line.unit,
        "batch_lot_number": line.batch_lot_number,
    }


def _serialize_receipt(r: ShipmentReceipt) -> dict[str, Any]:
    return {
        "id": r.id,
        "receipt_number": r.receipt_number,
        "manifest_id": r.manifest_id,
        "shipment_id": r.shipment_id,
        "product_id": r.product_id,
        "receiving_warehouse_id": r.receiving_warehouse_id,
        "receipt_sequence": r.receipt_sequence,
        "good_received_qty": r.good_received_qty,
        "damaged_received_qty": r.damaged_received_qty,
        "rejected_qty": r.rejected_qty,
        "batch_lot_number": r.batch_lot_number,
        "verification_status": r.verification_status,
        "reversed_receipt_id": r.reversed_receipt_id,
        "received_by": r.received_by,
        "received_at": r.received_at.isoformat() if r.received_at else None,
        "evidence_reference": r.evidence_reference,
        "remarks": r.remarks,
    }


def _serialize_manifest(
    m: ShipmentManifest, *, include_children: bool = False
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": m.id,
        "manifest_number": m.manifest_number,
        "shipment_id": m.shipment_id,
        "order_id": m.order_id,
        "product_id": m.product_id,
        "warehouse_id": m.warehouse_id,
        "distributor_id": m.distributor_id,
        "purchase_order_id": m.purchase_order_id,
        "expected_qty": m.expected_qty,
        "loaded_qty": m.loaded_qty,
        "unit": m.unit,
        "batch_lot_number": m.batch_lot_number,
        "dispatch_location": m.dispatch_location,
        "carrier_ref": m.carrier_ref,
        "verification_status": m.verification_status,
        "is_finalized": m.is_finalized,
        "evidence_reference": m.evidence_reference,
        "dispatched_by": m.dispatched_by,
        "dispatched_at": m.dispatched_at.isoformat() if m.dispatched_at else None,
        "notes": m.notes,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
    if include_children:
        data["lines"] = [_serialize_line(line) for line in m.lines]
        data["receipts"] = [
            _serialize_receipt(r)
            for r in sorted(m.receipts, key=lambda x: x.receipt_sequence)
        ]
    return data


def _serialize_reconciliation(rec: ShipmentReconciliation) -> dict[str, Any]:
    return {
        "id": rec.id,
        "shipment_id": rec.shipment_id,
        "manifest_id": rec.manifest_id,
        "loaded_qty": rec.loaded_qty,
        "total_good_received": rec.total_good_received,
        "total_damaged_received": rec.total_damaged_received,
        "remaining_qty": rec.remaining_qty,
        "missing_qty": rec.missing_qty,
        "investigation_status": rec.investigation_status,
        "discrepancy_type": rec.discrepancy_type,
        "severity_level": rec.severity_level,
        "discrepancy_reason": rec.discrepancy_reason,
        "investigation_notes": rec.investigation_notes,
        "root_cause": rec.root_cause,
        "disruption_id": rec.disruption_id,
        "assigned_operator_id": rec.assigned_operator_id,
        "evidence_reference": rec.evidence_reference,
        "audited_by": rec.audited_by,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }


@router.get("/overview")
def get_reconciliation_overview(
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    records = list(db.scalars(select(ShipmentReconciliation)).all())
    total_loaded = sum(r.loaded_qty for r in records)
    total_good = sum(r.total_good_received for r in records)
    total_damaged = sum(r.total_damaged_received for r in records)
    total_missing = sum(r.missing_qty for r in records)
    total_remaining = sum(r.remaining_qty for r in records)

    open_discrepancies = sum(
        1
        for r in records
        if r.investigation_status in {"DISCREPANCY_DETECTED", "UNDER_INVESTIGATION"}
    )
    resolved_discrepancies = sum(
        1 for r in records if r.investigation_status in {"RESOLVED", "CLOSED"}
    )
    fully_received_count = sum(
        1 for r in records if r.investigation_status == "FULLY_RECEIVED"
    )
    discrepancy_units = total_damaged + total_missing
    discrepancy_rate_pct = (
        round((discrepancy_units / total_loaded) * 100, 2) if total_loaded > 0 else 0.0
    )

    return {
        "total_manifests": len(records),
        "total_loaded_qty": total_loaded,
        "total_good_received": total_good,
        "total_damaged_received": total_damaged,
        "total_missing_qty": total_missing,
        "total_remaining_qty": total_remaining,
        "open_discrepancies": open_discrepancies,
        "resolved_discrepancies": resolved_discrepancies,
        "fully_received_count": fully_received_count,
        "discrepancy_rate_pct": discrepancy_rate_pct,
    }


@router.get("/metrics")
def get_reconciliation_metrics(
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    records = list(db.scalars(select(ShipmentReconciliation)).all())
    by_status: dict[str, int] = {}
    by_discrepancy_type: dict[str, int] = {}
    for rec in records:
        by_status[rec.investigation_status] = (
            by_status.get(rec.investigation_status, 0) + 1
        )
        if rec.discrepancy_type:
            by_discrepancy_type[rec.discrepancy_type] = (
                by_discrepancy_type.get(rec.discrepancy_type, 0) + 1
            )

    top_discrepancies = sorted(
        [r for r in records if r.missing_qty > 0 or r.total_damaged_received > 0],
        key=lambda r: (r.missing_qty + r.total_damaged_received),
        reverse=True,
    )[:10]

    return {
        "by_status": by_status,
        "by_discrepancy_type": by_discrepancy_type,
        "top_discrepancies": [_serialize_reconciliation(r) for r in top_discrepancies],
    }


@router.post("/manifests", status_code=201)
def create_manifest(
    body: CreateManifestBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    lines_payload = (
        [line.model_dump() for line in body.lines] if body.lines is not None else None
    )
    manifest = create_dispatch_manifest(
        db,
        shipment_id=body.shipment_id,
        loaded_qty=body.loaded_qty,
        expected_qty=body.expected_qty,
        product_id=body.product_id,
        warehouse_id=body.warehouse_id,
        order_id=body.order_id,
        distributor_id=body.distributor_id,
        purchase_order_id=body.purchase_order_id,
        unit=body.unit,
        batch_lot_number=body.batch_lot_number,
        dispatch_location=body.dispatch_location,
        carrier_ref=body.carrier_ref,
        evidence_reference=body.evidence_reference,
        notes=body.notes,
        lines=lines_payload,
        allow_excess_override=body.allow_excess_override,
        idempotency_key=body.idempotency_key,
        actor=user,
    )
    return _serialize_manifest(manifest, include_children=True)


@router.get("/manifests")
def list_manifests(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ShipmentManifest)
        .order_by(ShipmentManifest.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_serialize_manifest(m, include_children=True) for m in rows]


@router.get("/manifests/{manifest_id}")
def get_manifest(
    manifest_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    manifest = db.get(ShipmentManifest, manifest_id)
    if not manifest:
        raise HTTPException(status_code=404, detail="Manifest not found.")
    recon = db.scalar(
        select(ShipmentReconciliation).where(
            ShipmentReconciliation.manifest_id == manifest_id
        )
    )
    payload = _serialize_manifest(manifest, include_children=True)
    payload["reconciliation"] = (
        _serialize_reconciliation(recon) if recon is not None else None
    )
    return payload


@router.post("/receipts", status_code=201)
def create_goods_receipt(
    body: RecordReceiptBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    receipt, recon = record_goods_receipt(
        db,
        manifest_id=body.manifest_id,
        good_received_qty=body.good_received_qty,
        damaged_received_qty=body.damaged_received_qty,
        rejected_qty=body.rejected_qty,
        idempotency_key=body.idempotency_key,
        finalize_reconciliation=body.finalize_reconciliation,
        product_id=body.product_id,
        receiving_warehouse_id=body.receiving_warehouse_id,
        batch_lot_number=body.batch_lot_number,
        evidence_reference=body.evidence_reference,
        discrepancy_reason=body.discrepancy_reason,
        remarks=body.remarks,
        actor=user,
    )
    return {
        "receipt": _serialize_receipt(receipt),
        "reconciliation": _serialize_reconciliation(recon),
    }


@router.post("/receipts/{receipt_id}/reverse")
def reverse_goods_receipt(
    receipt_id: int,
    body: ReverseReceiptBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    recon = reverse_or_correct_receipt(
        db,
        receipt_id=receipt_id,
        reason=body.reason,
        actor=user,
    )
    receipt = db.get(ShipmentReceipt, receipt_id)
    return {
        "receipt": _serialize_receipt(receipt) if receipt else None,
        "reconciliation": _serialize_reconciliation(recon),
    }


@router.get("/records")
def list_reconciliation_records(
    investigation_status: str | None = None,
    discrepancy_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(ShipmentReconciliation)
    if investigation_status:
        query = query.where(
            ShipmentReconciliation.investigation_status == investigation_status
        )
    if discrepancy_only:
        query = query.where(
            (ShipmentReconciliation.missing_qty > 0)
            | (ShipmentReconciliation.total_damaged_received > 0)
        )
    rows = db.scalars(
        query.order_by(ShipmentReconciliation.id.desc()).offset(offset).limit(limit)
    ).all()
    return [_serialize_reconciliation(r) for r in rows]


@router.get("/records/{recon_id}")
def get_reconciliation_record(
    recon_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    recon = db.get(ShipmentReconciliation, recon_id)
    if not recon:
        raise HTTPException(status_code=404, detail="Reconciliation record not found.")
    manifest = db.get(ShipmentManifest, recon.manifest_id)
    payload = _serialize_reconciliation(recon)
    payload["manifest"] = (
        _serialize_manifest(manifest, include_children=True) if manifest else None
    )
    return payload


@router.patch("/records/{recon_id}/investigate")
def investigate_discrepancy(
    recon_id: int,
    body: InvestigateDiscrepancyBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    recon = update_discrepancy_investigation(
        db,
        recon_id=recon_id,
        investigation_status=body.investigation_status,
        actor=user,
        assigned_operator_id=body.assigned_operator_id,
        root_cause=body.root_cause,
        investigation_notes=body.investigation_notes,
        evidence_reference=body.evidence_reference,
    )
    return _serialize_reconciliation(recon)
