"""Role-scoped Notification Center, Preferences, Delivery Status & Retry FastAPI endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import current_user, writer
from app.db.database import get_db
from app.models.notifications import CustomerNotification, utcnow
from app.models.user import User
from app.services.notifications import (
    get_or_create_preferences,
    retry_notification_delivery,
    serialize_notification,
    serialize_preference,
    update_preferences,
)

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


class UpdatePreferencesBody(BaseModel):
    in_app_enabled: bool | None = None
    websocket_enabled: bool | None = None
    email_enabled: bool | None = None
    sms_enabled: bool | None = None
    email_address: str | None = Field(default=None, max_length=255)
    phone_number: str | None = Field(default=None, max_length=40)
    enabled_categories: list[str] | None = None
    min_priority: str | None = None


@router.get("")
def list_my_notifications(
    is_read: bool | None = None,
    category: str | None = None,
    priority: str | None = None,
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    query = select(CustomerNotification).where(
        CustomerNotification.recipient_user_id == user.id
    )
    if is_read is not None:
        query = query.where(CustomerNotification.is_read == is_read)
    if category:
        query = query.where(CustomerNotification.category == category.upper())
    if priority:
        query = query.where(CustomerNotification.priority == priority.upper())
    if search:
        term = f"%{search.strip()}%"
        query = query.where(
            CustomerNotification.title.ilike(term)
            | CustomerNotification.message.ilike(term)
        )

    all_matching = list(
        db.scalars(query.order_by(CustomerNotification.id.desc())).all()
    )
    total = len(all_matching)
    page = all_matching[offset : offset + limit]
    unread_count = db.scalar(
        select(func.count(CustomerNotification.id)).where(
            CustomerNotification.recipient_user_id == user.id,
            CustomerNotification.is_read.is_(False),
        )
    ) or 0
    return {
        "items": [serialize_notification(n) for n in page],
        "total": total,
        "unread_count": int(unread_count),
    }


@router.get("/unread-count")
def get_unread_count(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, int]:
    count = db.scalar(
        select(func.count(CustomerNotification.id)).where(
            CustomerNotification.recipient_user_id == user.id,
            CustomerNotification.is_read.is_(False),
        )
    ) or 0
    return {"unread_count": int(count)}


@router.get("/preferences")
def get_my_preferences(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    pref = get_or_create_preferences(db, user.id)
    db.commit()
    return serialize_preference(pref)


@router.patch("/preferences")
def update_my_preferences(
    body: UpdatePreferencesBody,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    if user.role == "viewer":
        raise HTTPException(403, "Viewers cannot modify notification preferences")
    pref = update_preferences(db, user=user, **body.model_dump())
    return serialize_preference(pref)


@router.patch("/read-all")
def mark_all_as_read(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    if user.role == "viewer":
        raise HTTPException(403, "Viewers cannot modify notification state")
    now = utcnow()
    unread = list(
        db.scalars(
            select(CustomerNotification).where(
                CustomerNotification.recipient_user_id == user.id,
                CustomerNotification.is_read.is_(False),
            )
        ).all()
    )
    for n in unread:
        n.is_read = True
        n.read_at = now
        if n.delivery_status != "FAILED":
            n.delivery_status = "READ"
        n.updated_at = now
    db.commit()
    return {"marked_read": len(unread)}


@router.get("/operations")
def list_operational_notifications(
    category: str | None = None,
    priority: str | None = None,
    delivery_status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(CustomerNotification).where(
        CustomerNotification.recipient_role.in_(("operator", "admin"))
    )
    if category:
        query = query.where(CustomerNotification.category == category.upper())
    if priority:
        query = query.where(CustomerNotification.priority == priority.upper())
    if delivery_status:
        query = query.where(
            CustomerNotification.delivery_status == delivery_status.upper()
        )
    rows = db.scalars(
        query.order_by(CustomerNotification.id.desc()).offset(offset).limit(limit)
    ).all()
    return [serialize_notification(r) for r in rows]


@router.get("/delivery-status")
def get_delivery_status_summary(
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    rows = list(db.scalars(select(CustomerNotification)).all())
    by_delivery_status: dict[str, int] = {}
    by_external_status: dict[str, int] = {}
    for r in rows:
        by_delivery_status[r.delivery_status] = (
            by_delivery_status.get(r.delivery_status, 0) + 1
        )
        by_external_status[r.external_status] = (
            by_external_status.get(r.external_status, 0) + 1
        )
    failed = [
        serialize_notification(r)
        for r in sorted(rows, key=lambda x: x.id, reverse=True)
        if r.delivery_status == "FAILED"
    ][:20]
    return {
        "total": len(rows),
        "by_delivery_status": by_delivery_status,
        "by_external_status": by_external_status,
        "failed_notifications": failed,
    }


@router.get("/distributor")
def list_distributor_notifications(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    if user.role not in {"distributor", "operator", "admin"}:
        raise HTTPException(403, "Distributor or operator role required")
    query = select(CustomerNotification).where(
        CustomerNotification.recipient_user_id == user.id,
        CustomerNotification.category == "DISTRIBUTOR",
    )
    rows = db.scalars(
        query.order_by(CustomerNotification.id.desc()).offset(offset).limit(limit)
    ).all()
    return [serialize_notification(r) for r in rows]


@router.post("/{notification_id}/retry")
def retry_delivery(
    notification_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    notif = retry_notification_delivery(db, notification_id=notification_id)
    return serialize_notification(notif)


@router.get("/{notification_id}")
def get_notification_detail(
    notification_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    notif = db.get(CustomerNotification, notification_id)
    if notif is None:
        raise HTTPException(404, "Notification not found")
    if notif.recipient_user_id != user.id:
        raise HTTPException(403, "Not authorised to access this notification")
    return serialize_notification(notif)


@router.patch("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    if user.role == "viewer":
        raise HTTPException(403, "Viewers cannot modify notification state")
    notif = db.get(CustomerNotification, notification_id)
    if notif is None:
        raise HTTPException(404, "Notification not found")
    if notif.recipient_user_id != user.id:
        raise HTTPException(403, "Not authorised to modify this notification")
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = utcnow()
        if notif.delivery_status != "FAILED":
            notif.delivery_status = "READ"
        notif.updated_at = utcnow()
        db.commit()
        db.refresh(notif)
    return serialize_notification(notif)
