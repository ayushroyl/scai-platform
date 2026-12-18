"""Partner Distributor Registry, Inventory, Discovery & Backup Sourcing FastAPI endpoints."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import current_user, writer
from app.db.database import get_db
from app.models.distributors import (
    BackupSourcingRequest,
    DistributorProductInventory,
    PartnerDistributor,
)
from app.models.inventory import utcnow
from app.models.product import Product
from app.models.user import User
from app.services.distributors import (
    approve_sourcing_request,
    cancel_sourcing_request,
    compute_distributor_available_stock,
    create_sourcing_request,
    discover_backup_distributors,
    distributor_respond_sourcing_request,
    import_distributor_inventory_csv,
    is_distributor_stock_stale,
    register_distributor,
    reject_sourcing_request_by_operator,
    upsert_distributor_inventory,
)

router = APIRouter(prefix="/api", tags=["Partner Distributors & Backup Sourcing"])


class DistributorCreateBody(BaseModel):
    distributor_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=150)
    location: str = Field(min_length=2, max_length=200)
    owner_user_id: int | None = None
    contact_person: str | None = None
    city_region: str | None = None
    service_coverage: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    partnership_status: str = "PENDING_VERIFICATION"
    reliability_score: float = Field(default=0.90, ge=0.0, le=1.0)
    avg_fulfilment_hours: float = Field(default=24.0, gt=0.0)
    is_synthetic: bool = False


class DistributorPatchBody(BaseModel):
    name: str | None = None
    location: str | None = None
    contact_person: str | None = None
    city_region: str | None = None
    service_coverage: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    partnership_status: str | None = None
    reliability_score: float | None = Field(default=None, ge=0.0, le=1.0)
    avg_fulfilment_hours: float | None = Field(default=None, gt=0.0)


class DistributorInventoryUpsertBody(BaseModel):
    product_id: int
    physical_stock: int = Field(ge=0)
    reserved_stock: int = Field(default=0, ge=0)
    damaged_stock: int = Field(default=0, ge=0)
    daily_capacity: int = Field(default=100, ge=0)
    emergency_capacity: int = Field(default=50, ge=0)
    unit_price: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    lead_time_days: int = Field(default=2, gt=0)
    verify_now: bool = True
    is_synthetic: bool = False


class DiscoveryQueryBody(BaseModel):
    product_id: int
    required_qty: int = Field(gt=0)
    target_lat: float | None = None
    target_lng: float | None = None
    exclude_stale: bool = False


class CreateSourcingRequestBody(BaseModel):
    distributor_inventory_id: int
    requested_qty: int = Field(gt=0)
    order_id: int | None = None
    recommendation_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)
    notes: str | None = None
    expires_hours: int = Field(default=48, gt=0, le=720)


class ReasonBody(BaseModel):
    reason: str | None = None


class DistributorRespondBody(BaseModel):
    accepted_qty: int | None = Field(default=None, gt=0)
    reason: str | None = None


class CsvImportBody(BaseModel):
    csv_text: str = Field(min_length=10)


def _serialize_distributor(d: PartnerDistributor) -> dict[str, Any]:
    return {
        "id": d.id,
        "distributor_code": d.distributor_code,
        "name": d.name,
        "owner_user_id": d.owner_user_id,
        "contact_person": d.contact_person,
        "location": d.location,
        "city_region": d.city_region,
        "service_coverage": d.service_coverage,
        "latitude": d.latitude,
        "longitude": d.longitude,
        "contact_email": d.contact_email,
        "contact_phone": d.contact_phone,
        "partnership_status": d.partnership_status,
        "reliability_score": d.reliability_score,
        "avg_fulfilment_hours": d.avg_fulfilment_hours,
        "last_verified_at": d.last_verified_at.isoformat() if d.last_verified_at else None,
        "is_synthetic": d.is_synthetic,
        "created_at": d.created_at.isoformat(),
        "updated_at": d.updated_at.isoformat(),
    }


def _serialize_dist_inv(
    inv: DistributorProductInventory, prod: Product | None, dist: PartnerDistributor | None
) -> dict[str, Any]:
    return {
        "id": inv.id,
        "distributor_id": inv.distributor_id,
        "distributor_code": dist.distributor_code if dist else None,
        "distributor_name": dist.name if dist else None,
        "product_id": inv.product_id,
        "sku": prod.sku if prod else None,
        "product_name": prod.name if prod else None,
        "physical_stock": inv.physical_stock,
        "reserved_stock": inv.reserved_stock,
        "damaged_stock": inv.damaged_stock,
        "available_stock": compute_distributor_available_stock(inv),
        "daily_capacity": inv.daily_capacity,
        "emergency_capacity": inv.emergency_capacity,
        "unit_price": str(inv.unit_price),
        "lead_time_days": inv.lead_time_days,
        "last_verified_at": inv.last_verified_at.isoformat() if inv.last_verified_at else None,
        "is_stale": is_distributor_stock_stale(inv),
        "is_synthetic": inv.is_synthetic,
        "updated_at": inv.updated_at.isoformat(),
    }


def _serialize_sourcing_req(
    db: Session, req: BackupSourcingRequest
) -> dict[str, Any]:
    d_inv = db.get(DistributorProductInventory, req.distributor_inventory_id)
    dist = db.get(PartnerDistributor, d_inv.distributor_id) if d_inv else None
    prod = db.get(Product, d_inv.product_id) if d_inv else None
    return {
        "id": req.id,
        "request_code": req.request_code,
        "order_id": req.order_id,
        "distributor_inventory_id": req.distributor_inventory_id,
        "distributor_id": dist.id if dist else None,
        "distributor_code": dist.distributor_code if dist else None,
        "distributor_name": dist.name if dist else None,
        "product_id": prod.id if prod else None,
        "sku": prod.sku if prod else None,
        "product_name": prod.name if prod else None,
        "recommendation_id": req.recommendation_id,
        "requested_qty": req.requested_qty,
        "allocated_qty": req.allocated_qty,
        "quoted_unit_price": str(req.quoted_unit_price),
        "estimated_delivery": req.estimated_delivery.isoformat() if req.estimated_delivery else None,
        "status": req.status,
        "notes": req.notes,
        "expires_at": req.expires_at.isoformat() if req.expires_at else None,
        "approved_by": req.approved_by,
        "approved_at": req.approved_at.isoformat() if req.approved_at else None,
        "responded_by": req.responded_by,
        "responded_at": req.responded_at.isoformat() if req.responded_at else None,
        "created_at": req.created_at.isoformat(),
        "updated_at": req.updated_at.isoformat(),
    }


def _require_owned_distributor(db: Session, user: User) -> PartnerDistributor:
    if user.role not in {"distributor", "admin", "operator"}:
        raise HTTPException(403, "Insufficient permissions for distributor portal")
    dist = db.scalar(
        select(PartnerDistributor).where(PartnerDistributor.owner_user_id == user.id)
    )
    if dist is None:
        raise HTTPException(404, "No partner distributor profile linked to this user")
    return dist


# ---------------- Operator / Admin Endpoints ----------------


@router.post("/distributors", status_code=201)
def create_distributor_endpoint(
    body: DistributorCreateBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    dist = register_distributor(db, **body.model_dump())
    return _serialize_distributor(dist)


@router.get("/distributors")
def list_distributors_endpoint(
    status: str | None = None,
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(PartnerDistributor)
    if status:
        query = query.where(PartnerDistributor.partnership_status == status)
    if search:
        pat = f"%{search}%"
        query = query.where(
            PartnerDistributor.name.ilike(pat)
            | PartnerDistributor.distributor_code.ilike(pat)
            | PartnerDistributor.location.ilike(pat)
        )
    rows = db.scalars(
        query.order_by(PartnerDistributor.id.asc()).offset(offset).limit(limit)
    ).all()
    return [_serialize_distributor(d) for d in rows]


@router.post("/distributors/import-csv")
def import_distributor_csv_endpoint(
    body: CsvImportBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    return import_distributor_inventory_csv(
        db, csv_text=body.csv_text, actor_user_id=user.id
    )


@router.get("/distributors/{distributor_id}")
def get_distributor_endpoint(
    distributor_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    dist = db.get(PartnerDistributor, distributor_id)
    if dist is None:
        raise HTTPException(404, "Distributor not found")
    return _serialize_distributor(dist)


@router.patch("/distributors/{distributor_id}")
def update_distributor_endpoint(
    distributor_id: int,
    body: DistributorPatchBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    dist = db.get(PartnerDistributor, distributor_id)
    if dist is None:
        raise HTTPException(404, "Distributor not found")
    for field, val in body.model_dump(exclude_unset=True).items():
        setattr(dist, field, val)
    if body.partnership_status == "ACTIVE":
        dist.last_verified_at = utcnow()
    db.commit()
    db.refresh(dist)
    return _serialize_distributor(dist)


@router.get("/distributors/{distributor_id}/inventory")
def list_distributor_inventory_endpoint(
    distributor_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    dist = db.get(PartnerDistributor, distributor_id)
    if dist is None:
        raise HTTPException(404, "Distributor not found")
    rows = db.scalars(
        select(DistributorProductInventory).where(
            DistributorProductInventory.distributor_id == distributor_id
        )
    ).all()
    prods = {p.id: p for p in db.scalars(select(Product)).all()}
    return [_serialize_dist_inv(r, prods.get(r.product_id), dist) for r in rows]


@router.put("/distributors/{distributor_id}/inventory")
def upsert_distributor_inventory_operator(
    distributor_id: int,
    body: DistributorInventoryUpsertBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    inv = upsert_distributor_inventory(
        db,
        distributor_id=distributor_id,
        actor_user_id=user.id,
        **body.model_dump(),
    )
    return _serialize_dist_inv(
        inv, db.get(Product, inv.product_id), db.get(PartnerDistributor, distributor_id)
    )


@router.get("/distributors/{distributor_id}/inventory/{product_id}")
def get_distributor_product_inv_endpoint(
    distributor_id: int,
    product_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    inv = db.scalar(
        select(DistributorProductInventory).where(
            DistributorProductInventory.distributor_id == distributor_id,
            DistributorProductInventory.product_id == product_id,
        )
    )
    if inv is None:
        raise HTTPException(404, "Distributor product inventory not found")
    return _serialize_dist_inv(
        inv, db.get(Product, product_id), db.get(PartnerDistributor, distributor_id)
    )


@router.get("/distributors/{distributor_id}/sourcing-requests")
def list_distributor_sourcing_requests_operator(
    distributor_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    inv_ids = list(
        db.scalars(
            select(DistributorProductInventory.id).where(
                DistributorProductInventory.distributor_id == distributor_id
            )
        ).all()
    )
    if not inv_ids:
        return []
    reqs = db.scalars(
        select(BackupSourcingRequest)
        .where(BackupSourcingRequest.distributor_inventory_id.in_(inv_ids))
        .order_by(BackupSourcingRequest.id.desc())
    ).all()
    return [_serialize_sourcing_req(db, r) for r in reqs]


@router.post("/sourcing/recommendations")
@router.get("/sourcing/recommendations")
def sourcing_recommendations_endpoint(
    product_id: int | None = None,
    required_qty: int | None = None,
    target_lat: float | None = None,
    target_lng: float | None = None,
    exclude_stale: bool = False,
    body: DiscoveryQueryBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    pid = body.product_id if body else product_id
    qty = body.required_qty if body else required_qty
    if pid is None or qty is None:
        raise HTTPException(400, "product_id and required_qty are required")
    return discover_backup_distributors(
        db,
        product_id=pid,
        required_qty=qty,
        target_lat=body.target_lat if body else target_lat,
        target_lng=body.target_lng if body else target_lng,
        exclude_stale=body.exclude_stale if body else exclude_stale,
    )


@router.post("/sourcing-requests", status_code=201)
def create_sourcing_request_endpoint(
    body: CreateSourcingRequestBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    req = create_sourcing_request(db, **body.model_dump())
    return _serialize_sourcing_req(db, req)


@router.get("/sourcing-requests")
def list_sourcing_requests_endpoint(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(BackupSourcingRequest)
    if status:
        query = query.where(BackupSourcingRequest.status == status)
    reqs = db.scalars(
        query.order_by(BackupSourcingRequest.id.desc()).offset(offset).limit(limit)
    ).all()
    return [_serialize_sourcing_req(db, r) for r in reqs]


@router.get("/sourcing-requests/{request_id}")
def get_sourcing_request_endpoint(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    req = db.get(BackupSourcingRequest, request_id)
    if req is None:
        raise HTTPException(404, "Sourcing request not found")
    return _serialize_sourcing_req(db, req)


@router.post("/sourcing-requests/{request_id}/approve")
def approve_sourcing_request_endpoint(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    req = db.get(BackupSourcingRequest, request_id)
    if req is None:
        raise HTTPException(404, "Sourcing request not found")
    updated = approve_sourcing_request(db, req=req, actor=user)
    return _serialize_sourcing_req(db, updated)


@router.post("/sourcing-requests/{request_id}/reject")
def reject_sourcing_request_endpoint(
    request_id: int,
    body: ReasonBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    req = db.get(BackupSourcingRequest, request_id)
    if req is None:
        raise HTTPException(404, "Sourcing request not found")
    updated = reject_sourcing_request_by_operator(
        db, req=req, actor=user, reason=body.reason if body else None
    )
    return _serialize_sourcing_req(db, updated)


@router.post("/sourcing-requests/{request_id}/cancel")
def cancel_sourcing_request_endpoint(
    request_id: int,
    body: ReasonBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    req = db.get(BackupSourcingRequest, request_id)
    if req is None:
        raise HTTPException(404, "Sourcing request not found")
    updated = cancel_sourcing_request(
        db, req=req, actor=user, reason=body.reason if body else None
    )
    return _serialize_sourcing_req(db, updated)


# ---------------- Distributor Self-Service Endpoints ----------------


@router.get("/distributor/me")
def get_my_distributor_profile(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    dist = _require_owned_distributor(db, user)
    return _serialize_distributor(dist)


@router.get("/distributor/me/inventory")
def get_my_distributor_inventory(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    dist = _require_owned_distributor(db, user)
    rows = db.scalars(
        select(DistributorProductInventory).where(
            DistributorProductInventory.distributor_id == dist.id
        )
    ).all()
    prods = {p.id: p for p in db.scalars(select(Product)).all()}
    return [_serialize_dist_inv(r, prods.get(r.product_id), dist) for r in rows]


@router.put("/distributor/me/inventory")
def update_my_distributor_inventory(
    body: DistributorInventoryUpsertBody,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    dist = _require_owned_distributor(db, user)
    inv = upsert_distributor_inventory(
        db,
        distributor_id=dist.id,
        actor_user_id=user.id,
        **body.model_dump(),
    )
    return _serialize_dist_inv(inv, db.get(Product, inv.product_id), dist)


@router.get("/distributor/me/sourcing-requests")
def get_my_distributor_requests(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    dist = _require_owned_distributor(db, user)
    inv_ids = list(
        db.scalars(
            select(DistributorProductInventory.id).where(
                DistributorProductInventory.distributor_id == dist.id
            )
        ).all()
    )
    if not inv_ids:
        return []
    reqs = db.scalars(
        select(BackupSourcingRequest)
        .where(BackupSourcingRequest.distributor_inventory_id.in_(inv_ids))
        .order_by(BackupSourcingRequest.id.desc())
    ).all()
    return [_serialize_sourcing_req(db, r) for r in reqs]


@router.post("/distributor/me/sourcing-requests/{request_id}/accept")
def accept_my_sourcing_request(
    request_id: int,
    body: DistributorRespondBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    dist = _require_owned_distributor(db, user)
    req = db.get(BackupSourcingRequest, request_id)
    if req is None:
        raise HTTPException(404, "Sourcing request not found")
    d_inv = db.get(DistributorProductInventory, req.distributor_inventory_id)
    if d_inv is None or d_inv.distributor_id != dist.id:
        raise HTTPException(403, "You are not authorised to respond to this sourcing request")
    updated = distributor_respond_sourcing_request(
        db,
        req=req,
        actor=user,
        accept=True,
        accepted_qty=body.accepted_qty if body else None,
        reason=body.reason if body else None,
    )
    return _serialize_sourcing_req(db, updated)


@router.post("/distributor/me/sourcing-requests/{request_id}/reject")
def reject_my_sourcing_request(
    request_id: int,
    body: DistributorRespondBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    dist = _require_owned_distributor(db, user)
    req = db.get(BackupSourcingRequest, request_id)
    if req is None:
        raise HTTPException(404, "Sourcing request not found")
    d_inv = db.get(DistributorProductInventory, req.distributor_inventory_id)
    if d_inv is None or d_inv.distributor_id != dist.id:
        raise HTTPException(403, "You are not authorised to respond to this sourcing request")
    updated = distributor_respond_sourcing_request(
        db,
        req=req,
        actor=user,
        accept=False,
        reason=body.reason if body else None,
    )
    return _serialize_sourcing_req(db, updated)
