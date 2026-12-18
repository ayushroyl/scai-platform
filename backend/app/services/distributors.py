"""Partner Distributor Registry, Discovery Engine, and Backup Sourcing Lifecycle Service."""

from __future__ import annotations

import csv
import io
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.models.distributors import (
    BackupSourcingRequest,
    DistributorProductInventory,
    PartnerDistributor,
)
from app.models.inventory import utcnow
from app.services.notifications import (
    emit_notification,
    emit_to_distributor,
    emit_to_operators,
)
from app.models.orders import CustomerOrder
from app.models.product import Product
from app.models.user import User

DEFAULT_STALE_HOURS = 72
ELIGIBLE_DISTRIBUTOR_STATUS = "ACTIVE"


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_distributor_available_stock(inv: DistributorProductInventory) -> int:
    return max(0, inv.physical_stock - inv.reserved_stock - inv.damaged_stock)


def is_distributor_stock_stale(
    inv: DistributorProductInventory, max_age_hours: int = DEFAULT_STALE_HOURS
) -> bool:
    verified = _ensure_utc(inv.last_verified_at)
    if verified is None:
        return True
    return (utcnow() - verified) > timedelta(hours=max_age_hours)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def _record_sourcing_notification(
    db: Session,
    *,
    order: CustomerOrder | None,
    category: str,
    title: str,
    message: str,
) -> None:
    if order is None or order.customer_user_id is None:
        return
    ev_type = (
        "DISTRIBUTOR_REQUEST_ACCEPTED"
        if "ACCEPT" in category or "CONFIRMED" in category
        else "DISTRIBUTOR_REQUEST_REJECTED"
        if "REJECT" in category
        else "DISTRIBUTOR_RESERVATION_CONFIRMED"
    )
    emit_notification(
        db,
        recipient_user_id=order.customer_user_id,
        recipient_role="customer",
        event_type=ev_type,
        category="ORDER",
        title=title,
        message=message,
        idempotency_key=f"dist-cust:{order.id}:{ev_type}:{category}",
        order_id=order.id,
        related_entity_type="CustomerOrder",
        related_entity_id=order.id,
        action_url="/orders",
    )


def register_distributor(
    db: Session,
    *,
    distributor_code: str,
    name: str,
    location: str,
    owner_user_id: int | None = None,
    contact_person: str | None = None,
    city_region: str | None = None,
    service_coverage: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    contact_email: str | None = None,
    contact_phone: str | None = None,
    partnership_status: str = "PENDING_VERIFICATION",
    reliability_score: float = 0.90,
    avg_fulfilment_hours: float = 24.0,
    is_synthetic: bool = False,
) -> PartnerDistributor:
    existing = db.scalar(
        select(PartnerDistributor).where(
            PartnerDistributor.distributor_code == distributor_code
        )
    )
    if existing is not None:
        raise HTTPException(409, f"Distributor code '{distributor_code}' already exists")

    dist = PartnerDistributor(
        distributor_code=distributor_code,
        name=name,
        owner_user_id=owner_user_id,
        contact_person=contact_person,
        location=location,
        city_region=city_region,
        service_coverage=service_coverage,
        latitude=latitude,
        longitude=longitude,
        contact_email=contact_email,
        contact_phone=contact_phone,
        partnership_status=partnership_status,
        reliability_score=reliability_score,
        avg_fulfilment_hours=avg_fulfilment_hours,
        last_verified_at=utcnow() if partnership_status == "ACTIVE" else None,
        is_synthetic=is_synthetic,
    )
    db.add(dist)
    db.commit()
    db.refresh(dist)
    return dist


def upsert_distributor_inventory(
    db: Session,
    *,
    distributor_id: int,
    product_id: int,
    physical_stock: int,
    reserved_stock: int = 0,
    damaged_stock: int = 0,
    daily_capacity: int = 100,
    emergency_capacity: int = 50,
    unit_price: Decimal = Decimal("0.00"),
    lead_time_days: int = 2,
    verify_now: bool = True,
    actor_user_id: int | None = None,
    is_synthetic: bool = False,
) -> DistributorProductInventory:
    if physical_stock < 0 or reserved_stock < 0 or damaged_stock < 0:
        raise HTTPException(400, "Inventory quantities cannot be negative")
    if reserved_stock + damaged_stock > physical_stock:
        raise HTTPException(
            400, "Reserved + damaged stock cannot exceed physical stock"
        )
    if db.get(PartnerDistributor, distributor_id) is None:
        raise HTTPException(404, "Partner distributor not found")
    if db.get(Product, product_id) is None:
        raise HTTPException(404, "Product not found")

    avail = physical_stock - reserved_stock - damaged_stock
    inv = db.scalar(
        select(DistributorProductInventory).where(
            DistributorProductInventory.distributor_id == distributor_id,
            DistributorProductInventory.product_id == product_id,
        )
    )
    now = utcnow()
    if inv is None:
        inv = DistributorProductInventory(
            distributor_id=distributor_id,
            product_id=product_id,
            physical_stock=physical_stock,
            reserved_stock=reserved_stock,
            damaged_stock=damaged_stock,
            available_stock=avail,
            daily_capacity=daily_capacity,
            emergency_capacity=emergency_capacity,
            unit_price=unit_price,
            lead_time_days=lead_time_days,
            last_verified_at=now if verify_now else None,
            updated_by=actor_user_id,
            is_synthetic=is_synthetic,
        )
        db.add(inv)
    else:
        inv.physical_stock = physical_stock
        inv.reserved_stock = reserved_stock
        inv.damaged_stock = damaged_stock
        inv.available_stock = avail
        inv.daily_capacity = daily_capacity
        inv.emergency_capacity = emergency_capacity
        inv.unit_price = unit_price
        inv.lead_time_days = lead_time_days
        if verify_now:
            inv.last_verified_at = now
        inv.updated_by = actor_user_id
        inv.is_synthetic = is_synthetic

    db.commit()
    db.refresh(inv)
    return inv


def import_distributor_inventory_csv(
    db: Session,
    *,
    csv_text: str,
    actor_user_id: int | None = None,
) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(csv_text))
    required = {"distributor_code", "sku", "physical_stock"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise HTTPException(
            400, f"CSV missing required columns: {sorted(required)}"
        )

    dist_by_code = {
        d.distributor_code: d for d in db.scalars(select(PartnerDistributor)).all()
    }
    prod_by_sku = {p.sku: p for p in db.scalars(select(Product)).all()}

    seen_keys: set[tuple[str, str]] = set()
    imported = 0
    errors: list[dict[str, Any]] = []

    for row_idx, row in enumerate(reader, start=2):
        d_code = (row.get("distributor_code") or "").strip()
        sku = (row.get("sku") or "").strip()
        key = (d_code, sku)
        if key in seen_keys:
            errors.append({"row": row_idx, "error": f"Duplicate record for {key}"})
            continue
        seen_keys.add(key)

        dist = dist_by_code.get(d_code)
        prod = prod_by_sku.get(sku)
        if dist is None or prod is None:
            errors.append(
                {"row": row_idx, "error": f"Unknown distributor '{d_code}' or SKU '{sku}'"}
            )
            continue

        try:
            phys = int(row["physical_stock"])
            res = int(row.get("reserved_stock") or 0)
            dmg = int(row.get("damaged_stock") or 0)
            price = Decimal(str(row.get("unit_price") or "0.00"))
            lt = int(row.get("lead_time_days") or 2)
            syn = str(row.get("is_synthetic", "false")).lower() == "true"
            upsert_distributor_inventory(
                db,
                distributor_id=dist.id,
                product_id=prod.id,
                physical_stock=phys,
                reserved_stock=res,
                damaged_stock=dmg,
                unit_price=price,
                lead_time_days=lt,
                verify_now=True,
                actor_user_id=actor_user_id,
                is_synthetic=syn,
            )
            imported += 1
        except (ValueError, HTTPException) as exc:
            msg = exc.detail if isinstance(exc, HTTPException) else str(exc)
            errors.append({"row": row_idx, "error": msg})

    return {
        "imported_count": imported,
        "error_count": len(errors),
        "errors": errors,
        "imported_at": utcnow().isoformat(),
    }


def discover_backup_distributors(
    db: Session,
    *,
    product_id: int,
    required_qty: int,
    target_lat: float | None = None,
    target_lng: float | None = None,
    exclude_stale: bool = False,
    stale_hours: int = DEFAULT_STALE_HOURS,
) -> dict[str, Any]:
    """Deterministic, explainable backup distributor discovery & partial-sourcing engine."""
    if required_qty <= 0:
        raise HTTPException(400, "required_qty must be positive")
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(404, f"Product {product_id} not found")

    rows = db.execute(
        select(DistributorProductInventory, PartnerDistributor)
        .join(
            PartnerDistributor,
            DistributorProductInventory.distributor_id == PartnerDistributor.id,
        )
        .where(
            DistributorProductInventory.product_id == product_id,
            PartnerDistributor.partnership_status == ELIGIBLE_DISTRIBUTOR_STATUS,
        )
    ).all()

    scored: list[dict[str, Any]] = []
    for inv, dist in rows:
        avail = compute_distributor_available_stock(inv)
        if avail <= 0:
            continue
        stale = is_distributor_stock_stale(inv, max_age_hours=stale_hours)
        if exclude_stale and stale:
            continue

        limitations: list[str] = []
        reasons: list[str] = [
            f"Partner status is ACTIVE with reliability score {dist.reliability_score:.2f}.",
            f"Verified available stock = {avail} units (lead time {inv.lead_time_days}d).",
        ]

        if target_lat is not None and target_lng is not None and dist.latitude is not None and dist.longitude is not None:
            dist_km = _haversine_km(target_lat, target_lng, dist.latitude, dist.longitude)
            dist_score = max(0.0, 20.0 - dist_km / 100.0)
            reasons.append(f"Distance from target: {dist_km} km.")
        else:
            dist_km = None
            dist_score = 10.0
            limitations.append("Coordinates unavailable; ranked without geographic distance.")

        if stale:
            fresh_score = 5.0
            limitations.append(f"Stock verification is stale or unverified (>{stale_hours}h).")
        else:
            fresh_score = 20.0
            reasons.append("Stock verification is fresh.")

        rel_score = dist.reliability_score * 40.0
        lt_score = max(0.0, 20.0 - inv.lead_time_days * 3.0)
        total_score = round(rel_score + fresh_score + lt_score + dist_score, 2)

        scored.append(
            {
                "distributor_id": dist.id,
                "distributor_code": dist.distributor_code,
                "distributor_name": dist.name,
                "distributor_inventory_id": inv.id,
                "product_id": product_id,
                "sku": product.sku,
                "location": dist.location,
                "available_stock": avail,
                "requested_qty": required_qty,
                "lead_time_days": inv.lead_time_days,
                "unit_price": str(inv.unit_price),
                "distance_km": dist_km,
                "reliability_score": dist.reliability_score,
                "stock_verified": not stale,
                "last_verified_at": inv.last_verified_at.isoformat() if inv.last_verified_at else None,
                "is_synthetic": inv.is_synthetic or dist.is_synthetic,
                "ranking_score": total_score,
                "reasons": reasons,
                "limitations": limitations,
            }
        )

    # Sort deterministically: single-distributor full fit first if fresh & high-score, then ranking_score desc
    scored.sort(
        key=lambda c: (
            -c["ranking_score"],
            -c["available_stock"],
            c["lead_time_days"],
            c["distributor_id"],
        )
    )

    remaining = required_qty
    recommended_plan: list[dict[str, Any]] = []
    for cand in scored:
        if remaining <= 0:
            cand["recommended_fulfill_qty"] = 0
            continue
        take = min(remaining, cand["available_stock"])
        cand["recommended_fulfill_qty"] = take
        cand["estimated_cost"] = str((Decimal(cand["unit_price"]) * Decimal(take)).quantize(Decimal("0.01")))
        remaining -= take
        recommended_plan.append(cand)

    total_fulfillable = required_qty - remaining
    return {
        "product_id": product_id,
        "sku": product.sku,
        "required_qty": required_qty,
        "total_fulfillable_qty": total_fulfillable,
        "remaining_shortage_qty": remaining,
        "partial_sourcing_required": len(recommended_plan) > 1,
        "candidates": scored,
        "recommended_plan": recommended_plan,
    }


def create_sourcing_request(
    db: Session,
    *,
    distributor_inventory_id: int,
    requested_qty: int,
    order_id: int | None = None,
    recommendation_id: str | None = None,
    idempotency_key: str | None = None,
    notes: str | None = None,
    expires_hours: int = 48,
) -> BackupSourcingRequest:
    if requested_qty <= 0:
        raise HTTPException(400, "requested_qty must be positive")

    idem = idempotency_key or f"BSR-{uuid4().hex[:12].upper()}"
    existing = db.scalar(
        select(BackupSourcingRequest).where(BackupSourcingRequest.idempotency_key == idem)
    )
    if existing is not None:
        return existing

    d_inv = db.get(DistributorProductInventory, distributor_inventory_id)
    if d_inv is None:
        raise HTTPException(404, "Distributor inventory record not found")
    dist = db.get(PartnerDistributor, d_inv.distributor_id)
    if dist is None or dist.partnership_status != ELIGIBLE_DISTRIBUTOR_STATUS:
        raise HTTPException(409, "Partner distributor is not ACTIVE and cannot receive sourcing requests")

    avail = compute_distributor_available_stock(d_inv)
    if requested_qty > avail:
        raise HTTPException(
            409, f"Requested quantity ({requested_qty}) exceeds verified available stock ({avail})"
        )

    order = db.get(CustomerOrder, order_id) if order_id is not None else None
    if order_id is not None and order is None:
        raise HTTPException(404, "Referenced customer order not found")

    now = utcnow()
    eta_dt = now + timedelta(days=d_inv.lead_time_days)
    req = BackupSourcingRequest(
        request_code=f"BSR-{uuid4().hex[:10].upper()}",
        order_id=order_id,
        distributor_inventory_id=distributor_inventory_id,
        recommendation_id=recommendation_id,
        requested_qty=requested_qty,
        allocated_qty=0,
        quoted_unit_price=d_inv.unit_price,
        estimated_delivery=eta_dt,
        status="PENDING_APPROVAL",
        idempotency_key=idem,
        notes=notes,
        expires_at=now + timedelta(hours=expires_hours),
    )
    db.add(req)
    db.flush()
    emit_to_distributor(
        db,
        distributor_id=dist.id,
        event_type="DISTRIBUTOR_SOURCING_REQUESTED",
        title=f"New Backup Sourcing Request: {req.request_code}",
        message=f"Requested {requested_qty} units (estimated delivery: {eta_dt.strftime('%d %B %Y')}).",
        base_idempotency_key=f"bsr-new:{req.id}",
        order_id=order_id,
        related_entity_type="BackupSourcingRequest",
        related_entity_id=req.id,
        action_url="/distributors",
    )
    _record_sourcing_notification(
        db,
        order=order,
        category="BACKUP_SOURCING_PROPOSED",
        title="Backup Sourcing Proposal Created",
        message=f"Proposed backup sourcing of {requested_qty} units from {dist.name} (pending operator approval).",
    )
    db.commit()
    db.refresh(req)
    return req


def approve_sourcing_request(
    db: Session, *, req: BackupSourcingRequest, actor: User, send_to_distributor: bool = True
) -> BackupSourcingRequest:
    if req.status not in {"DRAFT", "PENDING", "PENDING_APPROVAL"}:
        raise HTTPException(409, f"Cannot approve request in status '{req.status}'")
    d_inv = db.get(DistributorProductInventory, req.distributor_inventory_id)
    dist = db.get(PartnerDistributor, d_inv.distributor_id) if d_inv else None
    if dist is None or dist.partnership_status != ELIGIBLE_DISTRIBUTOR_STATUS:
        raise HTTPException(409, "Cannot approve request: distributor is no longer ACTIVE")

    req.approved_by = actor.id
    req.approved_at = utcnow()
    req.status = "SENT_TO_DISTRIBUTOR" if send_to_distributor else "APPROVED"
    order = db.get(CustomerOrder, req.order_id) if req.order_id else None
    _record_sourcing_notification(
        db,
        order=order,
        category="BACKUP_SOURCING_SENT",
        title="Backup Request Approved & Sent",
        message=f"Backup request {req.request_code} approved by {actor.username} and sent to {dist.name}.",
    )
    db.commit()
    db.refresh(req)
    return req


def reject_sourcing_request_by_operator(
    db: Session, *, req: BackupSourcingRequest, actor: User, reason: str | None = None
) -> BackupSourcingRequest:
    if req.status not in {"DRAFT", "PENDING", "PENDING_APPROVAL", "APPROVED", "SENT_TO_DISTRIBUTOR"}:
        raise HTTPException(409, f"Cannot reject request in status '{req.status}'")
    req.status = "REJECTED"
    req.responded_by = actor.id
    req.responded_at = utcnow()
    if reason:
        req.notes = f"{req.notes + ' | ' if req.notes else ''}Operator rejected: {reason}"
    db.commit()
    db.refresh(req)
    return req


def distributor_respond_sourcing_request(
    db: Session,
    *,
    req: BackupSourcingRequest,
    actor: User,
    accept: bool,
    accepted_qty: int | None = None,
    reason: str | None = None,
) -> BackupSourcingRequest:
    """Distributor accepts (full/partial) or rejects a SENT_TO_DISTRIBUTOR/APPROVED request."""
    if req.expires_at is not None and _ensure_utc(req.expires_at) < utcnow():  # type: ignore[operator]
        req.status = "EXPIRED"
        db.commit()
        raise HTTPException(409, "Backup sourcing request has expired")

    if req.status not in {"APPROVED", "SENT_TO_DISTRIBUTOR"}:
        raise HTTPException(
            409, f"Request in status '{req.status}' cannot be responded to by distributor"
        )

    d_inv = db.get(DistributorProductInventory, req.distributor_inventory_id)
    dist = db.get(PartnerDistributor, d_inv.distributor_id) if d_inv else None
    if dist is None or dist.partnership_status != ELIGIBLE_DISTRIBUTOR_STATUS:
        raise HTTPException(409, "Distributor is not ACTIVE")

    now = utcnow()
    order = db.get(CustomerOrder, req.order_id) if req.order_id else None

    if not accept:
        req.status = "REJECTED"
        req.responded_by = actor.id
        req.responded_at = now
        if reason:
            req.notes = f"{req.notes + ' | ' if req.notes else ''}Distributor rejected: {reason}"
        _record_sourcing_notification(
            db,
            order=order,
            category="BACKUP_SOURCING_REJECTED",
            title="Backup Sourcing Rejected",
            message=f"Distributor {dist.name} rejected backup request {req.request_code}.",
        )
        db.commit()
        db.refresh(req)
        return req

    qty_to_reserve = req.requested_qty if accepted_qty is None else accepted_qty
    if qty_to_reserve <= 0 or qty_to_reserve > req.requested_qty:
        raise HTTPException(
            400, f"accepted_qty must be between 1 and {req.requested_qty}"
        )

    # Atomic conditional UPDATE on DistributorProductInventory prevents concurrent overselling
    stmt = (
        update(DistributorProductInventory)
        .where(
            DistributorProductInventory.id == req.distributor_inventory_id,
            (
                DistributorProductInventory.physical_stock
                - DistributorProductInventory.reserved_stock
                - DistributorProductInventory.damaged_stock
            )
            >= qty_to_reserve,
        )
        .values(
            reserved_stock=DistributorProductInventory.reserved_stock + qty_to_reserve,
            available_stock=(
                DistributorProductInventory.physical_stock
                - (DistributorProductInventory.reserved_stock + qty_to_reserve)
                - DistributorProductInventory.damaged_stock
            ),
            updated_at=now,
        )
    )
    res = cast(CursorResult[Any], db.execute(stmt))
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(
            409, "Insufficient available distributor stock for atomic reservation"
        )

    req.allocated_qty = qty_to_reserve
    req.responded_by = actor.id
    req.responded_at = now
    req.status = "RESERVED"
    if qty_to_reserve < req.requested_qty:
        req.notes = f"{req.notes + ' | ' if req.notes else ''}Partially accepted ({qty_to_reserve}/{req.requested_qty})"

    _record_sourcing_notification(
        db,
        order=order,
        category="BACKUP_STOCK_RESERVED",
        title="Backup Stock Reserved",
        message=f"{dist.name} accepted and reserved {qty_to_reserve} units for request {req.request_code}.",
    )
    emit_to_operators(
        db,
        event_type="DISTRIBUTOR_REQUEST_ACCEPTED",
        title=f"Backup Sourcing Accepted: {req.request_code}",
        message=f"{dist.name} reserved {qty_to_reserve} units for request {req.request_code}.",
        base_idempotency_key=f"bsr-acc:{req.id}",
        order_id=req.order_id,
        distributor_id=dist.id,
        related_entity_type="BackupSourcingRequest",
        related_entity_id=req.id,
        action_url="/distributors",
    )
    db.commit()
    db.refresh(req)
    return req


def cancel_sourcing_request(
    db: Session, *, req: BackupSourcingRequest, actor: User, reason: str | None = None
) -> BackupSourcingRequest:
    if req.status in {"CANCELLED", "FULFILLED", "REJECTED", "EXPIRED"}:
        raise HTTPException(409, f"Cannot cancel request in status '{req.status}'")

    if req.status == "RESERVED" and req.allocated_qty > 0:
        # Conditional release prevents double-release
        rel_req = cast(
            CursorResult[Any],
            db.execute(
                update(BackupSourcingRequest)
                .where(
                    BackupSourcingRequest.id == req.id,
                    BackupSourcingRequest.status == "RESERVED",
                )
                .values(status="CANCELLED", updated_at=utcnow())
            ),
        )
        if rel_req.rowcount == 1:
            db.execute(
                update(DistributorProductInventory)
                .where(
                    DistributorProductInventory.id == req.distributor_inventory_id,
                    DistributorProductInventory.reserved_stock >= req.allocated_qty,
                )
                .values(
                    reserved_stock=DistributorProductInventory.reserved_stock - req.allocated_qty,
                    available_stock=(
                        DistributorProductInventory.physical_stock
                        - (DistributorProductInventory.reserved_stock - req.allocated_qty)
                        - DistributorProductInventory.damaged_stock
                    ),
                    updated_at=utcnow(),
                )
            )
    else:
        req.status = "CANCELLED"

    if reason:
        req.notes = f"{req.notes + ' | ' if req.notes else ''}Cancelled by {actor.username}: {reason}"
    db.commit()
    db.refresh(req)
    return req
