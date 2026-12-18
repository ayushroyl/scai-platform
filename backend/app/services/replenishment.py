"""Intelligent Inventory Replenishment, Forecasting Integration, Approval & PO Receipt Service."""

from __future__ import annotations

import math
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agentic_ai.adapters.demand_adapter import get_demand_adapter
from app.models.inventory import Inventory, InventoryTransaction, utcnow
from app.models.notifications import CustomerNotification
from app.models.orders import CustomerOrder, CustomerOrderItem, PurchaseOrder
from app.models.product import Product
from app.models.replenishment import (
    PurchaseOrderReceipt,
    ReplenishmentConfig,
    ReplenishmentRecommendation,
)
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.distributors import discover_backup_distributors
from app.services.orders import compute_available_stock

ELIGIBLE_INCOMING_PO_STATUSES = {"APPROVED", "ORDERED", "PARTIALLY_RECEIVED"}
_MONITOR_LOCK = threading.Lock()


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def get_or_create_replenishment_config(db: Session) -> ReplenishmentConfig:
    cfg = db.scalar(select(ReplenishmentConfig).order_by(ReplenishmentConfig.id.asc()))
    if cfg is None:
        cfg = ReplenishmentConfig(
            review_period_days=7,
            service_level_z=1.65,
            default_horizon_days=14,
            auto_monitor_enabled=True,
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def compute_eligible_incoming_qty(
    db: Session, *, product_id: int, warehouse_id: int
) -> tuple[int, list[PurchaseOrder]]:
    """Sum remaining unreceived units from APPROVED/ORDERED/PARTIALLY_RECEIVED POs only."""
    pos = list(
        db.scalars(
            select(PurchaseOrder).where(
                PurchaseOrder.product_id == product_id,
                PurchaseOrder.warehouse_id == warehouse_id,
                PurchaseOrder.status.in_(ELIGIBLE_INCOMING_PO_STATUSES),
            )
        ).all()
    )
    total = sum(max(0, po.ordered_qty - po.received_qty) for po in pos)
    return total, pos


def _forecast_demand_for_product(
    db: Session,
    *,
    product: Product,
    inv: Inventory,
    warehouse: Warehouse,
    horizon_days: int,
) -> dict[str, Any]:
    """Use M5 XGBoost adapter if SKU maps cleanly; otherwise return explicit operational fallback."""
    store_hint = "CA_1" if "_" not in warehouse.code else warehouse.code
    if horizon_days in (7, 14, 28):
        try:
            res = get_demand_adapter().forecast(
                product_id=product.sku,
                store_id=store_hint,
                horizon_days=horizon_days,
            )
            horizon_total = float(res["predicted_demand"])
            daily_avg = round(horizon_total / max(1, int(res["forecast_horizon_days"])), 3)
            return {
                "daily_demand": daily_avg,
                "horizon_demand": horizon_total,
                "forecast_source": "M5 XGBoost (benchmark)",
                "data_freshness": "historical_m5_model",
                "is_fallback": False,
                "is_synthetic": False,
            }
        except (KeyError, ValueError, FileNotFoundError):
            pass

    # Operational fallback using recent customer order items or inventory safety stock
    recent_items = list(
        db.scalars(
            select(CustomerOrderItem).where(CustomerOrderItem.product_id == product.id)
        ).all()
    )
    if recent_items:
        avg_daily = max(1.0, sum(i.ordered_qty for i in recent_items) / 30.0)
        src = "operational_order_history_fallback"
    else:
        avg_daily = max(1.0, float(inv.safety_stock) / max(1, inv.lead_time_days))
        src = "operational_safety_policy_fallback"

    return {
        "daily_demand": round(avg_daily, 3),
        "horizon_demand": round(avg_daily * horizon_days, 2),
        "forecast_source": src,
        "data_freshness": "live_operational_fallback",
        "is_fallback": True,
        "is_synthetic": False,
    }


def evaluate_replenishment(
    db: Session,
    *,
    product_id: int,
    warehouse_id: int,
    review_period_days: int | None = None,
    service_level_z: float | None = None,
    moq: int = 1,
    pack_size: int = 1,
    demand_std: float | None = None,
    lead_time_std: float | None = None,
    daily_demand_override: float | None = None,
) -> dict[str, Any]:
    """Centralized, explainable inventory replenishment calculation engine."""
    product = db.get(Product, product_id)
    warehouse = db.get(Warehouse, warehouse_id)
    if product is None or warehouse is None:
        raise HTTPException(404, "Product or Warehouse not found")

    inv = db.scalar(
        select(Inventory).where(
            Inventory.product_id == product_id,
            Inventory.warehouse_id == warehouse_id,
        )
    )
    if inv is None:
        raise HTTPException(404, "Inventory record not found for product and warehouse")

    cfg = get_or_create_replenishment_config(db)
    review_days = cfg.review_period_days if review_period_days is None else review_period_days
    z = cfg.service_level_z if service_level_z is None else service_level_z

    on_hand = inv.on_hand_qty if inv.on_hand_qty > 0 or inv.reserved_qty > 0 or inv.damaged_qty > 0 else inv.available_stock
    available_qty = compute_available_stock(inv)
    eligible_incoming_qty, eligible_pos = compute_eligible_incoming_qty(
        db, product_id=product_id, warehouse_id=warehouse_id
    )

    lead_time = max(1, inv.lead_time_days)
    horizon_days = lead_time + review_days
    if daily_demand_override is not None:
        fc = {
            "daily_demand": max(0.0, float(daily_demand_override)),
            "horizon_demand": round(max(0.0, float(daily_demand_override)) * horizon_days, 2),
            "forecast_source": "caller_override",
            "data_freshness": "caller_provided",
            "is_fallback": True,
            "is_synthetic": False,
        }
    else:
        fc = _forecast_demand_for_product(
            db,
            product=product,
            inv=inv,
            warehouse=warehouse,
            horizon_days=7 if horizon_days <= 7 else (14 if horizon_days <= 14 else 28),
        )
    daily_demand = float(fc["daily_demand"])

    # Safety stock: statistical when variability inputs exist, else explicit fallback policy
    if demand_std is not None and lead_time_std is not None and demand_std >= 0 and lead_time_std >= 0:
        safety_stock = math.ceil(
            z * math.sqrt(lead_time * (demand_std ** 2) + (daily_demand ** 2) * (lead_time_std ** 2))
        )
        ss_method = "statistical_demand_leadtime"
    else:
        safety_stock = max(inv.safety_stock, math.ceil(z * daily_demand * math.sqrt(lead_time) * 0.5))
        ss_method = "fallback_policy"

    rop = math.ceil(daily_demand * lead_time) + safety_stock
    target_stock = math.ceil(daily_demand * horizon_days) + safety_stock
    projected_stock = available_qty + eligible_incoming_qty
    basic_shortage = max(0, target_stock - projected_stock)

    # EOQ only when valid cost parameters exist (never invent missing costs)
    unit_cost = float(product.unit_cost or 0)
    holding_rate = float(product.holding_rate or 0)
    ordering_cost = float(product.ordering_cost or 0)
    eoq: int | None = None
    eoq_available = False
    if unit_cost > 0 and holding_rate > 0 and ordering_cost > 0 and daily_demand > 0:
        annual_demand = daily_demand * 365.0
        holding_cost = unit_cost * holding_rate
        eoq = max(1, round(math.sqrt((2.0 * annual_demand * ordering_cost) / holding_cost)))
        eoq_available = True

    if basic_shortage > 0:
        raw_qty = max(basic_shortage, eoq or 0)
        raw_qty = max(raw_qty, max(1, moq))
        if pack_size > 1:
            raw_qty = math.ceil(raw_qty / pack_size) * pack_size
        recommended_qty = raw_qty
    else:
        recommended_qty = 0

    now = utcnow()
    overdue_pos = [
        po.po_number
        for po in eligible_pos
        if po.expected_arrival is not None and _ensure_utc(po.expected_arrival) < now  # type: ignore[operator]
    ]

    # Compare active partner distributors via Phase 4 discovery
    backup_options: list[dict[str, Any]] = []
    if basic_shortage > 0:
        disc = discover_backup_distributors(
            db,
            product_id=product_id,
            required_qty=basic_shortage,
            target_lat=warehouse.latitude,
            target_lng=warehouse.longitude,
        )
        backup_options = disc["recommended_plan"]

    suggested_dist_id = backup_options[0]["distributor_id"] if backup_options else None
    suggested_supplier = (
        f"Partner: {backup_options[0]['distributor_name']}"
        if backup_options
        else f"Primary Supplier (LT {lead_time}d)"
    )
    est_cost = (
        (Decimal(str(unit_cost)) * Decimal(recommended_qty)).quantize(Decimal("0.01"))
        if unit_cost > 0 and recommended_qty > 0
        else None
    )

    reason_parts = [
        f"Projected stock ({available_qty} avail + {eligible_incoming_qty} eligible incoming = {projected_stock}) "
        f"vs Target ({target_stock} = {horizon_days}d demand + {safety_stock} safety stock, ROP={rop})."
    ]
    if basic_shortage > 0:
        reason_parts.append(f"Net shortage = {basic_shortage} units; recommended order = {recommended_qty} units.")
    else:
        reason_parts.append("Projected stock covers replenishment horizon; no order required.")
    if not eoq_available:
        reason_parts.append("EOQ unavailable due to missing unit_cost/holding_rate/ordering_cost.")

    return {
        "product_id": product_id,
        "sku": product.sku,
        "product_name": product.name,
        "warehouse_id": warehouse_id,
        "warehouse_name": warehouse.name,
        "on_hand_qty": on_hand,
        "reserved_qty": inv.reserved_qty,
        "damaged_qty": inv.damaged_qty,
        "available_qty": available_qty,
        "eligible_incoming_qty": eligible_incoming_qty,
        "projected_qty": projected_stock,
        "forecast_daily_demand": daily_demand,
        "forecast_horizon_days": horizon_days,
        "forecast_demand_total": round(daily_demand * horizon_days, 2),
        "forecast_source": fc["forecast_source"],
        "data_freshness": fc["data_freshness"],
        "safety_stock": safety_stock,
        "safety_stock_method": ss_method,
        "reorder_point": rop,
        "target_stock": target_stock,
        "basic_shortage": basic_shortage,
        "eoq": eoq,
        "eoq_available": eoq_available,
        "recommended_qty": recommended_qty,
        "below_rop": projected_stock <= rop,
        "overdue_po_numbers": overdue_pos,
        "suggested_supplier_ref": suggested_supplier,
        "suggested_distributor_id": suggested_dist_id,
        "estimated_lead_time_days": lead_time,
        "estimated_cost": str(est_cost) if est_cost is not None else None,
        "backup_distributor_options": backup_options,
        "reason": " ".join(reason_parts),
    }


def generate_replenishment_recommendation(
    db: Session,
    *,
    product_id: int,
    warehouse_id: int,
    idempotency_key: str | None = None,
    expires_hours: int = 48,
) -> ReplenishmentRecommendation:
    """Persist an explainable replenishment recommendation without duplicating active ones."""
    if idempotency_key:
        existing = db.scalar(
            select(ReplenishmentRecommendation).where(
                ReplenishmentRecommendation.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            return existing

    # Prevent competing monitoring jobs from creating duplicate active recommendations
    active = db.scalar(
        select(ReplenishmentRecommendation).where(
            ReplenishmentRecommendation.product_id == product_id,
            ReplenishmentRecommendation.warehouse_id == warehouse_id,
            ReplenishmentRecommendation.status.in_(("GENERATED", "PENDING_REVIEW", "APPROVED")),
        )
    )
    if active is not None:
        return active

    calc = evaluate_replenishment(db, product_id=product_id, warehouse_id=warehouse_id)
    now = utcnow()
    rec = ReplenishmentRecommendation(
        recommendation_code=f"REP-{uuid4().hex[:10].upper()}",
        product_id=product_id,
        warehouse_id=warehouse_id,
        on_hand_qty=calc["on_hand_qty"],
        reserved_qty=calc["reserved_qty"],
        damaged_qty=calc["damaged_qty"],
        available_qty=calc["available_qty"],
        eligible_incoming_qty=calc["eligible_incoming_qty"],
        forecast_daily_demand=calc["forecast_daily_demand"],
        forecast_horizon_days=calc["forecast_horizon_days"],
        forecast_demand_total=calc["forecast_demand_total"],
        forecast_source=calc["forecast_source"],
        safety_stock=calc["safety_stock"],
        safety_stock_method=calc["safety_stock_method"],
        reorder_point=calc["reorder_point"],
        eoq=calc["eoq"],
        recommended_qty=calc["recommended_qty"],
        suggested_supplier_ref=calc["suggested_supplier_ref"],
        suggested_distributor_id=calc["suggested_distributor_id"],
        estimated_lead_time_days=calc["estimated_lead_time_days"],
        estimated_cost=Decimal(calc["estimated_cost"]) if calc["estimated_cost"] else None,
        reason=calc["reason"],
        data_freshness=calc["data_freshness"],
        is_synthetic=False,
        status="PENDING_REVIEW",
        idempotency_key=idempotency_key or f"rep-auto-{product_id}-{warehouse_id}-{now.strftime('%Y%m%d%H%M%S')}-{uuid4().hex[:6]}",
        expires_at=now + timedelta(hours=expires_hours),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def approve_replenishment_recommendation(
    db: Session,
    *,
    rec_id: int,
    actor: User,
    override_qty: int | None = None,
    override_reason: str | None = None,
) -> tuple[ReplenishmentRecommendation, PurchaseOrder]:
    """Atomically approve a recommendation and create one Purchase Order (idempotent)."""
    rec = db.get(ReplenishmentRecommendation, rec_id)
    if rec is None:
        raise HTTPException(404, "Replenishment recommendation not found")
    if rec.expires_at is not None and _ensure_utc(rec.expires_at) < utcnow():  # type: ignore[operator]
        rec.status = "EXPIRED"
        db.commit()
        raise HTTPException(409, "Replenishment recommendation has expired")

    if rec.status == "PURCHASE_ORDER_CREATED" and rec.purchase_order_id is not None:
        po_existing = db.get(PurchaseOrder, rec.purchase_order_id)
        assert po_existing is not None
        return rec, po_existing

    order_qty = rec.recommended_qty if override_qty is None else int(override_qty)
    if order_qty <= 0:
        raise HTTPException(400, "Order quantity must be positive to create a purchase order")
    if override_qty is not None and override_qty > rec.recommended_qty and not override_reason:
        raise HTTPException(400, "Explicit override_reason is required when exceeding recommended_qty")

    now = utcnow()
    # Conditional UPDATE prevents concurrent duplicate approvals from creating 2 POs
    upd = cast(
        CursorResult[Any],
        db.execute(
            update(ReplenishmentRecommendation)
            .where(
                ReplenishmentRecommendation.id == rec_id,
                ReplenishmentRecommendation.status.in_(("GENERATED", "PENDING_REVIEW")),
            )
            .values(
                status="PURCHASE_ORDER_CREATED",
                approved_by=actor.id,
                approved_at=now,
                updated_at=now,
            )
        ),
    )
    if upd.rowcount != 1:
        db.rollback()
        db.refresh(rec)
        if rec.purchase_order_id is not None:
            po_existing = db.get(PurchaseOrder, rec.purchase_order_id)
            if po_existing is not None:
                return rec, po_existing
        raise HTTPException(409, f"Recommendation in status '{rec.status}' cannot be approved")

    product = db.get(Product, rec.product_id)
    unit_cost = product.unit_cost if product and product.unit_cost is not None else Decimal("0.00")
    po = PurchaseOrder(
        po_number=f"PO-{uuid4().hex[:10].upper()}",
        product_id=rec.product_id,
        warehouse_id=rec.warehouse_id,
        supplier_ref=rec.suggested_supplier_ref or "Primary Supplier",
        ordered_qty=order_qty,
        received_qty=0,
        unit_cost=unit_cost,
        status="APPROVED",
        expected_arrival=now + timedelta(days=rec.estimated_lead_time_days or 7),
        created_by=actor.id,
    )
    db.add(po)
    db.flush()

    db.execute(
        update(ReplenishmentRecommendation)
        .where(ReplenishmentRecommendation.id == rec_id)
        .values(
            purchase_order_id=po.id,
            reason=f"{rec.reason} | Approved by {actor.username}"
            + (f" (override: {override_reason})" if override_reason else ""),
        )
    )
    db.execute(
        update(Inventory)
        .where(
            Inventory.product_id == rec.product_id,
            Inventory.warehouse_id == rec.warehouse_id,
        )
        .values(
            incoming_qty=Inventory.incoming_qty + order_qty,
            reorder_point=rec.reorder_point,
            updated_at=now,
        )
    )
    db.commit()
    db.refresh(rec)
    db.refresh(po)
    return rec, po


def reject_replenishment_recommendation(
    db: Session, *, rec_id: int, actor: User, reason: str | None = None
) -> ReplenishmentRecommendation:
    rec = db.get(ReplenishmentRecommendation, rec_id)
    if rec is None:
        raise HTTPException(404, "Replenishment recommendation not found")
    if rec.status not in {"GENERATED", "PENDING_REVIEW"}:
        raise HTTPException(409, f"Cannot reject recommendation in status '{rec.status}'")
    rec.status = "REJECTED"
    rec.approved_by = actor.id
    rec.approved_at = utcnow()
    if reason:
        rec.reason = f"{rec.reason} | Rejected by {actor.username}: {reason}"
    db.commit()
    db.refresh(rec)
    return rec


def receive_purchase_order_atomic(
    db: Session,
    *,
    po_id: int,
    received_qty: int,
    damaged_qty: int = 0,
    idempotency_key: str,
    actor: User,
    notes: str | None = None,
) -> tuple[PurchaseOrder, PurchaseOrderReceipt]:
    """Atomically record verified PO receipt without double-counting on concurrent retries."""
    if received_qty < 0 or damaged_qty < 0 or (received_qty + damaged_qty) <= 0:
        raise HTTPException(400, "Received + damaged quantity must be positive")

    existing_rcpt = db.scalar(
        select(PurchaseOrderReceipt).where(
            PurchaseOrderReceipt.idempotency_key == idempotency_key
        )
    )
    if existing_rcpt is not None:
        po_ex = db.get(PurchaseOrder, po_id)
        assert po_ex is not None
        return po_ex, existing_rcpt

    po = db.get(PurchaseOrder, po_id)
    if po is None:
        raise HTTPException(404, "Purchase order not found")
    if po.status in {"CANCELLED", "RECEIVED"}:
        raise HTTPException(409, f"Purchase order in status '{po.status}' cannot receive goods")

    total_rcpt = received_qty + damaged_qty
    now = utcnow()

    # Conditional UPDATE ensures concurrent receipts never exceed ordered_qty
    upd = cast(
        CursorResult[Any],
        db.execute(
            update(PurchaseOrder)
            .where(
                PurchaseOrder.id == po_id,
                PurchaseOrder.status.in_(("APPROVED", "ORDERED", "PARTIALLY_RECEIVED")),
                (PurchaseOrder.received_qty + total_rcpt) <= PurchaseOrder.ordered_qty,
            )
            .values(
                received_qty=PurchaseOrder.received_qty + total_rcpt,
                updated_at=now,
            )
        ),
    )
    if upd.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Receipt quantity exceeds remaining purchase order quantity")

    rcpt = PurchaseOrderReceipt(
        receipt_code=f"POR-{uuid4().hex[:10].upper()}",
        purchase_order_id=po_id,
        received_qty=received_qty,
        damaged_qty=damaged_qty,
        idempotency_key=idempotency_key,
        received_by=actor.id,
        notes=notes,
    )
    db.add(rcpt)

    # Update PO status & linked recommendation status
    db.flush()
    db.refresh(po)
    new_status = "RECEIVED" if po.received_qty >= po.ordered_qty else "PARTIALLY_RECEIVED"
    po.status = new_status
    db.execute(
        update(ReplenishmentRecommendation)
        .where(ReplenishmentRecommendation.purchase_order_id == po.id)
        .values(status=new_status, updated_at=now)
    )

    # Credit physical on-hand & available stock only upon verified receipt
    inv = db.scalar(
        select(Inventory).where(
            Inventory.product_id == po.product_id,
            Inventory.warehouse_id == po.warehouse_id,
        )
    )
    if inv is not None:
        new_incoming = max(0, inv.incoming_qty - total_rcpt)
        db.execute(
            update(Inventory)
            .where(Inventory.id == inv.id)
            .values(
                on_hand_qty=Inventory.on_hand_qty + total_rcpt,
                damaged_qty=Inventory.damaged_qty + damaged_qty,
                available_stock=Inventory.available_stock + received_qty,
                incoming_qty=new_incoming,
                updated_at=now,
            )
        )
        if received_qty > 0:
            db.add(
                InventoryTransaction(
                    inventory_id=inv.id,
                    transaction_type="IN",
                    quantity=received_qty,
                    reason=f"PO receipt {po.po_number} ({rcpt.receipt_code})",
                    created_by=actor.id,
                )
            )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_rcpt = db.scalar(
            select(PurchaseOrderReceipt).where(
                PurchaseOrderReceipt.idempotency_key == idempotency_key
            )
        )
        if existing_rcpt is not None:
            po_ex = db.get(PurchaseOrder, po_id)
            assert po_ex is not None
            return po_ex, existing_rcpt
        raise

    db.refresh(po)
    db.refresh(rcpt)
    return po, rcpt


def run_replenishment_monitoring_cycle(db: Session) -> dict[str, Any]:
    """Evaluate all inventory records and generate non-duplicate recommendations when below ROP."""
    if not _MONITOR_LOCK.acquire(blocking=False):
        return {
            "evaluated_count": 0,
            "alerts_count": 0,
            "alerts": [],
            "skipped_overlap": True,
            "monitored_at": utcnow().isoformat(),
        }
    try:
        cfg = get_or_create_replenishment_config(db)
        inventories = list(db.scalars(select(Inventory).order_by(Inventory.id.asc())).all())
        evaluated = 0
        alerts: list[dict[str, Any]] = []

        for inv in inventories:
            evaluated += 1
            calc = evaluate_replenishment(
                db, product_id=inv.product_id, warehouse_id=inv.warehouse_id
            )
            if calc["below_rop"] and calc["recommended_qty"] > 0:
                rec = generate_replenishment_recommendation(
                    db, product_id=inv.product_id, warehouse_id=inv.warehouse_id
                )
                alerts.append(
                    {
                        "product_id": inv.product_id,
                        "sku": calc["sku"],
                        "warehouse_id": inv.warehouse_id,
                        "projected_qty": calc["projected_qty"],
                        "reorder_point": calc["reorder_point"],
                        "recommendation_code": rec.recommendation_code,
                    }
                )

        cfg.last_monitored_at = utcnow()
        cfg.last_monitor_summary = f"Evaluated {evaluated} SKUs; {len(alerts)} below ROP."
        db.commit()
        return {
            "evaluated_count": evaluated,
            "alerts_count": len(alerts),
            "alerts": alerts,
            "skipped_overlap": False,
            "monitored_at": cfg.last_monitored_at.isoformat(),
        }
    finally:
        _MONITOR_LOCK.release()
