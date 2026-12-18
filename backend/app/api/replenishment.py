"""Intelligent Inventory Replenishment, Purchase Order & Monitoring FastAPI endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import writer
from app.db.database import get_db
from app.models.inventory import Inventory, utcnow
from app.models.orders import PurchaseOrder
from app.models.product import Product
from app.models.replenishment import ReplenishmentRecommendation
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.replenishment import (
    _ensure_utc,
    approve_replenishment_recommendation,
    evaluate_replenishment,
    generate_replenishment_recommendation,
    get_or_create_replenishment_config,
    receive_purchase_order_atomic,
    reject_replenishment_recommendation,
    run_replenishment_monitoring_cycle,
)
from app.services.replenishment_scheduler import replenishment_scheduler

router = APIRouter(prefix="/api", tags=["Intelligent Replenishment & Purchase Orders"])


class GenerateRecommendationBody(BaseModel):
    product_id: int
    warehouse_id: int
    idempotency_key: str | None = Field(default=None, max_length=128)
    expires_hours: int = Field(default=48, gt=0, le=720)


class ApproveRecommendationBody(BaseModel):
    override_qty: int | None = Field(default=None, gt=0)
    override_reason: str | None = None


class RejectRecommendationBody(BaseModel):
    reason: str | None = None


class ReceivePurchaseOrderBody(BaseModel):
    received_qty: int = Field(ge=0)
    damaged_qty: int = Field(default=0, ge=0)
    idempotency_key: str = Field(min_length=4, max_length=128)
    notes: str | None = None


class UpdateConfigBody(BaseModel):
    review_period_days: int = Field(ge=1, le=90)
    service_level_z: float = Field(ge=0.5, le=3.5)
    default_horizon_days: int = Field(ge=7, le=90)
    auto_monitor_enabled: bool = True


def _serialize_rec(
    rec: ReplenishmentRecommendation,
    prod: Product | None,
    wh: Warehouse | None,
) -> dict[str, Any]:
    return {
        "id": rec.id,
        "recommendation_code": rec.recommendation_code,
        "product_id": rec.product_id,
        "sku": prod.sku if prod else None,
        "product_name": prod.name if prod else None,
        "warehouse_id": rec.warehouse_id,
        "warehouse_name": wh.name if wh else None,
        "on_hand_qty": rec.on_hand_qty,
        "reserved_qty": rec.reserved_qty,
        "damaged_qty": rec.damaged_qty,
        "available_qty": rec.available_qty,
        "eligible_incoming_qty": rec.eligible_incoming_qty,
        "forecast_daily_demand": rec.forecast_daily_demand,
        "forecast_horizon_days": rec.forecast_horizon_days,
        "forecast_demand_total": rec.forecast_demand_total,
        "forecast_source": rec.forecast_source,
        "safety_stock": rec.safety_stock,
        "safety_stock_method": rec.safety_stock_method,
        "reorder_point": rec.reorder_point,
        "eoq": rec.eoq,
        "recommended_qty": rec.recommended_qty,
        "suggested_supplier_ref": rec.suggested_supplier_ref,
        "suggested_distributor_id": rec.suggested_distributor_id,
        "estimated_lead_time_days": rec.estimated_lead_time_days,
        "estimated_cost": str(rec.estimated_cost) if rec.estimated_cost is not None else None,
        "reason": rec.reason,
        "data_freshness": rec.data_freshness,
        "is_synthetic": rec.is_synthetic,
        "status": rec.status,
        "purchase_order_id": rec.purchase_order_id,
        "approved_by": rec.approved_by,
        "approved_at": rec.approved_at.isoformat() if rec.approved_at else None,
        "expires_at": rec.expires_at.isoformat() if rec.expires_at else None,
        "created_at": rec.created_at.isoformat(),
    }


def _serialize_po(po: PurchaseOrder, prod: Product | None, wh: Warehouse | None) -> dict[str, Any]:
    now = utcnow()
    exp = _ensure_utc(po.expected_arrival)
    is_overdue = bool(
        exp is not None
        and exp < now
        and po.status in {"APPROVED", "ORDERED", "PARTIALLY_RECEIVED"}
    )
    return {
        "id": po.id,
        "po_number": po.po_number,
        "product_id": po.product_id,
        "sku": prod.sku if prod else None,
        "product_name": prod.name if prod else None,
        "warehouse_id": po.warehouse_id,
        "warehouse_name": wh.name if wh else None,
        "supplier_ref": po.supplier_ref,
        "ordered_qty": po.ordered_qty,
        "received_qty": po.received_qty,
        "remaining_qty": max(0, po.ordered_qty - po.received_qty),
        "unit_cost": str(po.unit_cost),
        "status": po.status,
        "is_overdue": is_overdue,
        "expected_arrival": po.expected_arrival.isoformat() if po.expected_arrival else None,
        "created_at": po.created_at.isoformat(),
    }


@router.get("/replenishment/overview")
def replenishment_overview(
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    invs = list(db.scalars(select(Inventory).order_by(Inventory.id.asc())).all())
    analyses = [
        evaluate_replenishment(db, product_id=i.product_id, warehouse_id=i.warehouse_id)
        for i in invs
    ]
    below_rop = [a for a in analyses if a["below_rop"]]
    critical = [a for a in analyses if a["available_qty"] <= 0]
    pending_recs = len(
        db.scalars(
            select(ReplenishmentRecommendation).where(
                ReplenishmentRecommendation.status.in_(("GENERATED", "PENDING_REVIEW"))
            )
        ).all()
    )
    open_pos = list(
        db.scalars(
            select(PurchaseOrder).where(
                PurchaseOrder.status.in_(("APPROVED", "ORDERED", "PARTIALLY_RECEIVED"))
            )
        ).all()
    )
    now = utcnow()
    overdue_count = sum(
        1
        for po in open_pos
        if po.expected_arrival is not None and _ensure_utc(po.expected_arrival) < now  # type: ignore[operator]
    )
    cfg = get_or_create_replenishment_config(db)
    return {
        "total_monitored": len(analyses),
        "below_reorder_point": len(below_rop),
        "critical_stockouts": len(critical),
        "pending_recommendations": pending_recs,
        "approved_purchase_orders": len(open_pos),
        "overdue_purchase_orders": overdue_count,
        "last_monitored_at": cfg.last_monitored_at.isoformat() if cfg.last_monitored_at else None,
        "alerts": below_rop,
    }


@router.get("/replenishment/analysis")
def replenishment_analysis(
    product_id: int | None = None,
    warehouse_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(Inventory)
    if product_id is not None:
        query = query.where(Inventory.product_id == product_id)
    if warehouse_id is not None:
        query = query.where(Inventory.warehouse_id == warehouse_id)
    invs = list(db.scalars(query.order_by(Inventory.id.asc())).all())
    return [
        evaluate_replenishment(db, product_id=i.product_id, warehouse_id=i.warehouse_id)
        for i in invs
    ]


@router.post("/replenishment/recommendations", status_code=201)
def create_recommendation_endpoint(
    body: GenerateRecommendationBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    rec = generate_replenishment_recommendation(db, **body.model_dump())
    return _serialize_rec(
        rec, db.get(Product, rec.product_id), db.get(Warehouse, rec.warehouse_id)
    )


@router.get("/replenishment/recommendations")
def list_recommendations_endpoint(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(ReplenishmentRecommendation)
    if status:
        query = query.where(ReplenishmentRecommendation.status == status)
    recs = db.scalars(
        query.order_by(ReplenishmentRecommendation.id.desc()).offset(offset).limit(limit)
    ).all()
    prods = {p.id: p for p in db.scalars(select(Product)).all()}
    whs = {w.id: w for w in db.scalars(select(Warehouse)).all()}
    return [_serialize_rec(r, prods.get(r.product_id), whs.get(r.warehouse_id)) for r in recs]


@router.get("/replenishment/recommendations/{rec_id}")
def get_recommendation_detail(
    rec_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    rec = db.get(ReplenishmentRecommendation, rec_id)
    if rec is None:
        raise HTTPException(404, "Replenishment recommendation not found")
    return _serialize_rec(
        rec, db.get(Product, rec.product_id), db.get(Warehouse, rec.warehouse_id)
    )


@router.post("/replenishment/recommendations/{rec_id}/approve")
def approve_recommendation_endpoint(
    rec_id: int,
    body: ApproveRecommendationBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    rec, po = approve_replenishment_recommendation(
        db,
        rec_id=rec_id,
        actor=user,
        override_qty=body.override_qty if body else None,
        override_reason=body.override_reason if body else None,
    )
    return {
        "recommendation": _serialize_rec(
            rec, db.get(Product, rec.product_id), db.get(Warehouse, rec.warehouse_id)
        ),
        "purchase_order": _serialize_po(
            po, db.get(Product, po.product_id), db.get(Warehouse, po.warehouse_id)
        ),
    }


@router.post("/replenishment/recommendations/{rec_id}/reject")
def reject_recommendation_endpoint(
    rec_id: int,
    body: RejectRecommendationBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    rec = reject_replenishment_recommendation(
        db, rec_id=rec_id, actor=user, reason=body.reason if body else None
    )
    return _serialize_rec(
        rec, db.get(Product, rec.product_id), db.get(Warehouse, rec.warehouse_id)
    )


@router.get("/purchase-orders")
def list_purchase_orders_endpoint(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(PurchaseOrder)
    if status:
        query = query.where(PurchaseOrder.status == status)
    pos = db.scalars(
        query.order_by(PurchaseOrder.id.desc()).offset(offset).limit(limit)
    ).all()
    prods = {p.id: p for p in db.scalars(select(Product)).all()}
    whs = {w.id: w for w in db.scalars(select(Warehouse)).all()}
    return [_serialize_po(p, prods.get(p.product_id), whs.get(p.warehouse_id)) for p in pos]


@router.post("/purchase-orders/{po_id}/receive")
def receive_purchase_order_endpoint(
    po_id: int,
    body: ReceivePurchaseOrderBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    po, rcpt = receive_purchase_order_atomic(
        db,
        po_id=po_id,
        received_qty=body.received_qty,
        damaged_qty=body.damaged_qty,
        idempotency_key=body.idempotency_key,
        actor=user,
        notes=body.notes,
    )
    return {
        "purchase_order": _serialize_po(
            po, db.get(Product, po.product_id), db.get(Warehouse, po.warehouse_id)
        ),
        "receipt": {
            "id": rcpt.id,
            "receipt_code": rcpt.receipt_code,
            "received_qty": rcpt.received_qty,
            "damaged_qty": rcpt.damaged_qty,
            "received_at": rcpt.received_at.isoformat(),
        },
    }


@router.post("/replenishment/monitor")
def trigger_monitoring_endpoint(
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    return run_replenishment_monitoring_cycle(db)


@router.get("/replenishment/monitor/status")
def get_monitoring_status_endpoint(
    user: User = Depends(writer),
) -> dict[str, Any]:
    return replenishment_scheduler.status()


@router.get("/replenishment/config")
def get_config_endpoint(
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    cfg = get_or_create_replenishment_config(db)
    return {
        "review_period_days": cfg.review_period_days,
        "service_level_z": cfg.service_level_z,
        "default_horizon_days": cfg.default_horizon_days,
        "auto_monitor_enabled": cfg.auto_monitor_enabled,
        "last_monitored_at": cfg.last_monitored_at.isoformat() if cfg.last_monitored_at else None,
        "last_monitor_summary": cfg.last_monitor_summary,
    }


@router.put("/replenishment/config")
def update_config_endpoint(
    body: UpdateConfigBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    cfg = get_or_create_replenishment_config(db)
    cfg.review_period_days = body.review_period_days
    cfg.service_level_z = body.service_level_z
    cfg.default_horizon_days = body.default_horizon_days
    cfg.auto_monitor_enabled = body.auto_monitor_enabled
    db.commit()
    db.refresh(cfg)
    return {
        "review_period_days": cfg.review_period_days,
        "service_level_z": cfg.service_level_z,
        "default_horizon_days": cfg.default_horizon_days,
        "auto_monitor_enabled": cfg.auto_monitor_enabled,
        "last_monitored_at": cfg.last_monitored_at.isoformat() if cfg.last_monitored_at else None,
        "last_monitor_summary": cfg.last_monitor_summary,
    }
