"""Central event-driven notification service, event catalogue, preferences & delivery tracking."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.distributors import PartnerDistributor
from app.models.notifications import CustomerNotification, NotificationPreference, utcnow
from app.models.user import User
from app.services.websocket import dispatch_ws_notification

VALID_CATEGORIES = {
    "ORDER",
    "INVENTORY",
    "SHIPMENT",
    "DISRUPTION",
    "RECONCILIATION",
    "RECOVERY",
    "REPLENISHMENT",
    "DISTRIBUTOR",
    "SYSTEM",
}
VALID_PRIORITIES = ("LOW", "NORMAL", "HIGH", "CRITICAL")
PRIORITY_RANK = {p: idx for idx, p in enumerate(VALID_PRIORITIES)}

# Stable business-event-to-notification mapping: event_type -> (category, default_priority)
EVENT_CATALOGUE: dict[str, tuple[str, str]] = {
    "ORDER_PLACED": ("ORDER", "NORMAL"),
    "ORDER_CONFIRMED": ("ORDER", "NORMAL"),
    "ORDER_PARTIALLY_ALLOCATED": ("ORDER", "HIGH"),
    "ORDER_ALLOCATED": ("ORDER", "NORMAL"),
    "ORDER_BACKORDERED": ("ORDER", "HIGH"),
    "ORDER_CANCELLED": ("ORDER", "NORMAL"),
    "ORDER_DISPATCHED": ("ORDER", "NORMAL"),
    "ORDER_DELIVERED": ("ORDER", "NORMAL"),
    "INVENTORY_LOW_STOCK": ("INVENTORY", "HIGH"),
    "INVENTORY_CRITICAL_STOCKOUT": ("INVENTORY", "CRITICAL"),
    "INVENTORY_RECONCILIATION_ISSUE": ("INVENTORY", "HIGH"),
    "SHIPMENT_DISPATCHED": ("SHIPMENT", "NORMAL"),
    "SHIPMENT_IN_TRANSIT": ("SHIPMENT", "LOW"),
    "SHIPMENT_DELAY_RISK": ("SHIPMENT", "HIGH"),
    "SHIPMENT_DELAYED": ("SHIPMENT", "HIGH"),
    "SHIPMENT_ETA_UPDATED": ("SHIPMENT", "NORMAL"),
    "SHIPMENT_PARTIALLY_RECEIVED": ("SHIPMENT", "NORMAL"),
    "SHIPMENT_DELIVERED": ("SHIPMENT", "NORMAL"),
    "DISRUPTION_REPORTED": ("DISRUPTION", "HIGH"),
    "DISRUPTION_VERIFIED": ("DISRUPTION", "CRITICAL"),
    "DISRUPTION_AFFECTS_ORDER": ("DISRUPTION", "HIGH"),
    "DISRUPTION_AFFECTS_SHIPMENT": ("DISRUPTION", "CRITICAL"),
    "RECONCILIATION_DISCREPANCY": ("RECONCILIATION", "HIGH"),
    "RECONCILIATION_CARGO_DAMAGED": ("RECONCILIATION", "HIGH"),
    "RECONCILIATION_GOODS_MISSING": ("RECONCILIATION", "CRITICAL"),
    "RECONCILIATION_INVESTIGATION_OPEN": ("RECONCILIATION", "HIGH"),
    "RECONCILIATION_RESOLVED": ("RECONCILIATION", "NORMAL"),
    "RECOVERY_PLAN_PENDING": ("RECOVERY", "HIGH"),
    "RECOVERY_PLAN_APPROVED": ("RECOVERY", "NORMAL"),
    "RECOVERY_PLAN_REJECTED": ("RECOVERY", "NORMAL"),
    "RECOVERY_INITIATED": ("RECOVERY", "HIGH"),
    "RECOVERY_COMPLETED": ("RECOVERY", "NORMAL"),
    "RECOVERY_FAILED": ("RECOVERY", "CRITICAL"),
    "REPLENISHMENT_RECOMMENDATION": ("REPLENISHMENT", "HIGH"),
    "PO_RECEIPT_DISCREPANCY": ("REPLENISHMENT", "HIGH"),
    "DISTRIBUTOR_SOURCING_REQUESTED": ("DISTRIBUTOR", "HIGH"),
    "DISTRIBUTOR_REQUEST_ACCEPTED": ("DISTRIBUTOR", "NORMAL"),
    "DISTRIBUTOR_REQUEST_REJECTED": ("DISTRIBUTOR", "HIGH"),
    "DISTRIBUTOR_REQUEST_CANCELLED": ("DISTRIBUTOR", "NORMAL"),
    "DISTRIBUTOR_RESERVATION_CONFIRMED": ("DISTRIBUTOR", "NORMAL"),
    "DISTRIBUTOR_FULFILMENT_COMPLETED": ("DISTRIBUTOR", "NORMAL"),
    "SYSTEM_NOTICE": ("SYSTEM", "NORMAL"),
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?[0-9]{7,15}$")

# Optional test/external provider hooks (disabled unless configured)
_email_hook: Callable[[str, str, str], tuple[bool, str | None]] | None = None
_sms_hook: Callable[[str, str], tuple[bool, str | None]] | None = None


def set_external_provider_hooks(
    *,
    email_hook: Callable[[str, str, str], tuple[bool, str | None]] | None = None,
    sms_hook: Callable[[str, str], tuple[bool, str | None]] | None = None,
) -> None:
    """Register optional provider hooks (primarily for testing failure/retry without paid services)."""
    global _email_hook, _sms_hook
    _email_hook = email_hook
    _sms_hook = sms_hook


def is_email_configured() -> bool:
    return bool(os.getenv("SCAI_SMTP_HOST") or _email_hook is not None)


def is_sms_configured() -> bool:
    return bool(os.getenv("SCAI_SMS_WEBHOOK_URL") or _sms_hook is not None)


def serialize_notification(n: CustomerNotification) -> dict[str, Any]:
    return {
        "id": n.id,
        "recipient_user_id": n.recipient_user_id,
        "recipient_role": n.recipient_role,
        "event_id": n.event_id,
        "event_type": n.event_type,
        "category": n.category,
        "priority": n.priority,
        "title": n.title,
        "message": n.message,
        "order_id": n.order_id,
        "shipment_id": n.shipment_id,
        "disruption_id": n.disruption_id,
        "distributor_id": n.distributor_id,
        "related_entity_type": n.related_entity_type,
        "related_entity_id": n.related_entity_id,
        "action_url": n.action_url,
        "channel": n.channel,
        "delivery_status": n.delivery_status,
        "delivery_attempts": n.delivery_attempts,
        "last_delivery_error": n.last_delivery_error,
        "external_status": n.external_status,
        "is_read": n.is_read,
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "created_at": n.created_at.isoformat() if n.created_at else None,
        "updated_at": n.updated_at.isoformat() if n.updated_at else None,
    }


def serialize_preference(p: NotificationPreference) -> dict[str, Any]:
    try:
        cats = json.loads(p.enabled_categories or "[]")
    except Exception:
        cats = sorted(VALID_CATEGORIES)
    return {
        "user_id": p.user_id,
        "in_app_enabled": p.in_app_enabled,
        "websocket_enabled": p.websocket_enabled,
        "email_enabled": p.email_enabled,
        "sms_enabled": p.sms_enabled,
        "email_address": p.email_address,
        "phone_number": p.phone_number,
        "enabled_categories": cats,
        "min_priority": p.min_priority,
        "email_provider_configured": is_email_configured(),
        "sms_provider_configured": is_sms_configured(),
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


def get_or_create_preferences(db: Session, user_id: int) -> NotificationPreference:
    pref = db.scalar(
        select(NotificationPreference).where(NotificationPreference.user_id == user_id)
    )
    if pref is None:
        pref = NotificationPreference(
            user_id=user_id,
            in_app_enabled=True,
            websocket_enabled=True,
            email_enabled=False,
            sms_enabled=False,
            enabled_categories=json.dumps(sorted(VALID_CATEGORIES)),
            min_priority="LOW",
        )
        if not db.in_transaction():
            db.begin()
        try:
            with db.begin_nested():
                db.add(pref)
                db.flush()
        except IntegrityError:
            pref = db.scalar(
                select(NotificationPreference).where(
                    NotificationPreference.user_id == user_id
                )
            )
            assert pref is not None
    return pref


def update_preferences(
    db: Session,
    *,
    user: User,
    in_app_enabled: bool | None = None,
    websocket_enabled: bool | None = None,
    email_enabled: bool | None = None,
    sms_enabled: bool | None = None,
    email_address: str | None = None,
    phone_number: str | None = None,
    enabled_categories: list[str] | None = None,
    min_priority: str | None = None,
) -> NotificationPreference:
    pref = get_or_create_preferences(db, user.id)
    if email_address is not None and email_address != "":
        if not _EMAIL_RE.match(email_address):
            raise HTTPException(400, "Invalid email address format")
        pref.email_address = email_address
    elif email_address == "":
        pref.email_address = None

    if phone_number is not None and phone_number != "":
        if not _PHONE_RE.match(phone_number):
            raise HTTPException(400, "Invalid phone number format")
        pref.phone_number = phone_number
    elif phone_number == "":
        pref.phone_number = None

    if in_app_enabled is not None:
        # Operators/admins cannot disable mandatory in-app critical alerting
        pref.in_app_enabled = True if user.role in {"operator", "admin"} else in_app_enabled
    if websocket_enabled is not None:
        pref.websocket_enabled = websocket_enabled
    if email_enabled is not None:
        pref.email_enabled = email_enabled
    if sms_enabled is not None:
        pref.sms_enabled = sms_enabled
    if enabled_categories is not None:
        cleaned = [c.upper() for c in enabled_categories if c.upper() in VALID_CATEGORIES]
        if user.role in {"operator", "admin"}:
            for mandatory in ("DISRUPTION", "RECONCILIATION", "RECOVERY"):
                if mandatory not in cleaned:
                    cleaned.append(mandatory)
        pref.enabled_categories = json.dumps(sorted(set(cleaned)))
    if min_priority is not None:
        prio = min_priority.upper()
        if prio not in VALID_PRIORITIES:
            raise HTTPException(400, f"Invalid min_priority: {min_priority}")
        pref.min_priority = prio
    pref.updated_at = utcnow()
    db.commit()
    db.refresh(pref)
    return pref


def _should_deliver(pref: NotificationPreference, role: str, category: str, priority: str) -> bool:
    if role in {"operator", "admin"} and priority == "CRITICAL":
        return True
    if not pref.in_app_enabled:
        return False
    try:
        allowed_cats = set(json.loads(pref.enabled_categories or "[]"))
    except Exception:
        allowed_cats = VALID_CATEGORIES
    if allowed_cats and category not in allowed_cats:
        return False
    return PRIORITY_RANK.get(priority, 1) >= PRIORITY_RANK.get(pref.min_priority, 0)


def _attempt_external_channels(
    notif: CustomerNotification, pref: NotificationPreference
) -> tuple[str, str | None]:
    """Attempt optional email/SMS delivery only if user consented AND provider is configured."""
    wants_email = pref.email_enabled and bool(pref.email_address)
    wants_sms = pref.sms_enabled and bool(pref.phone_number)
    if not wants_email and not wants_sms:
        return "NOT_CONFIGURED", None

    errors: list[str] = []
    any_configured = False
    any_sent = False

    if wants_email:
        if is_email_configured() and _email_hook is not None and pref.email_address:
            any_configured = True
            ok, err = _email_hook(pref.email_address, notif.title, notif.message)
            if ok:
                any_sent = True
            else:
                errors.append(err or "Email provider delivery failed")
        elif is_email_configured():
            any_configured = True
            errors.append("SMTP runtime transport not bound")

    if wants_sms:
        if is_sms_configured() and _sms_hook is not None and pref.phone_number:
            any_configured = True
            ok, err = _sms_hook(pref.phone_number, notif.message)
            if ok:
                any_sent = True
            else:
                errors.append(err or "SMS provider delivery failed")
        elif is_sms_configured():
            any_configured = True
            errors.append("SMS runtime transport not bound")

    if not any_configured:
        return "NOT_CONFIGURED", None
    if errors and not any_sent:
        return "FAILED", "; ".join(errors)
    if errors:
        return "PARTIAL_FAILURE", "; ".join(errors)
    return "DELIVERED", None


def emit_notification(
    db: Session,
    *,
    recipient_user_id: int,
    recipient_role: str,
    event_type: str,
    title: str,
    message: str,
    category: str | None = None,
    priority: str | None = None,
    event_id: str | None = None,
    idempotency_key: str | None = None,
    order_id: int | None = None,
    shipment_id: int | None = None,
    disruption_id: int | None = None,
    distributor_id: int | None = None,
    related_entity_type: str | None = None,
    related_entity_id: int | None = None,
    action_url: str | None = None,
    auto_commit: bool = False,
) -> CustomerNotification | None:
    """Persist and deliver a notification linked to a verified business event."""
    if idempotency_key:
        existing = db.scalar(
            select(CustomerNotification).where(
                CustomerNotification.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            return existing

    cat_default, prio_default = EVENT_CATALOGUE.get(event_type, ("SYSTEM", "NORMAL"))
    resolved_category = (category or cat_default).upper()
    resolved_priority = (priority or prio_default).upper()
    if resolved_priority not in VALID_PRIORITIES:
        resolved_priority = "NORMAL"

    pref = get_or_create_preferences(db, recipient_user_id)
    if not _should_deliver(pref, recipient_role, cat_default, resolved_priority):
        return None

    notif = CustomerNotification(
        recipient_user_id=recipient_user_id,
        recipient_role=recipient_role,
        event_id=event_id,
        event_type=event_type,
        category=resolved_category,
        priority=resolved_priority,
        title=title[:150],
        message=message,
        order_id=order_id,
        shipment_id=shipment_id,
        disruption_id=disruption_id,
        distributor_id=distributor_id,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
        action_url=action_url,
        channel="IN_APP",
        delivery_status="PENDING",
        delivery_attempts=1,
        external_status="NOT_CONFIGURED",
        idempotency_key=idempotency_key,
    )
    try:
        db.add(notif)
        db.flush()
    except IntegrityError:
        if idempotency_key:
            db.rollback()
            return db.scalar(
                select(CustomerNotification).where(
                    CustomerNotification.idempotency_key == idempotency_key
                )
            )
        raise

    ext_status, ext_err = _attempt_external_channels(notif, pref)
    notif.external_status = ext_status
    if ext_err:
        notif.last_delivery_error = ext_err
        notif.delivery_status = "FAILED"

    if pref.websocket_enabled:
        ws_sent = dispatch_ws_notification(recipient_user_id, serialize_notification(notif))
        if ws_sent and notif.delivery_status != "FAILED":
            notif.delivery_status = "DELIVERED"

    if auto_commit:
        db.commit()
        db.refresh(notif)
    else:
        db.flush()
    return notif


def emit_to_operators(
    db: Session,
    *,
    event_type: str,
    title: str,
    message: str,
    base_idempotency_key: str,
    category: str | None = None,
    priority: str | None = None,
    event_id: str | None = None,
    order_id: int | None = None,
    shipment_id: int | None = None,
    disruption_id: int | None = None,
    distributor_id: int | None = None,
    related_entity_type: str | None = None,
    related_entity_id: int | None = None,
    action_url: str | None = None,
    warehouse_id: int | None = None,
    strict_warehouse_scope: bool = False,
) -> list[CustomerNotification]:
    from sqlalchemy import or_

    query = select(User)
    if strict_warehouse_scope or warehouse_id is not None:
        if warehouse_id is not None:
            query = query.where(
                or_(
                    User.role == "admin",
                    (User.role == "operator")
                    & (User.assigned_warehouse_id == warehouse_id),
                )
            )
        else:
            # Fail-closed: if strict warehouse scope is enabled and no warehouse is associated, notify admins only
            query = query.where(User.role == "admin")
    else:
        query = query.where(User.role.in_(("operator", "admin")))

    operators = list(db.scalars(query).all())
    created: list[CustomerNotification] = []
    for op in operators:
        n = emit_notification(
            db,
            recipient_user_id=op.id,
            recipient_role=op.role,
            event_type=event_type,
            title=title,
            message=message,
            category=category,
            priority=priority,
            event_id=event_id,
            idempotency_key=f"{base_idempotency_key}:op:{op.id}",
            order_id=order_id,
            shipment_id=shipment_id,
            disruption_id=disruption_id,
            distributor_id=distributor_id,
            related_entity_type=related_entity_type,
            related_entity_id=related_entity_id,
            action_url=action_url,
        )
        if n is not None:
            created.append(n)
    return created


def emit_to_distributor(
    db: Session,
    *,
    distributor_id: int,
    event_type: str,
    title: str,
    message: str,
    base_idempotency_key: str,
    priority: str | None = None,
    event_id: str | None = None,
    order_id: int | None = None,
    related_entity_type: str | None = None,
    related_entity_id: int | None = None,
    action_url: str | None = None,
) -> CustomerNotification | None:
    dist = db.get(PartnerDistributor, distributor_id)
    if dist is None or dist.owner_user_id is None:
        return None
    owner = db.get(User, dist.owner_user_id)
    if owner is None:
        return None
    return emit_notification(
        db,
        recipient_user_id=owner.id,
        recipient_role=owner.role,
        event_type=event_type,
        title=title,
        message=message,
        category="DISTRIBUTOR",
        priority=priority,
        event_id=event_id,
        idempotency_key=f"{base_idempotency_key}:dist:{distributor_id}",
        order_id=order_id,
        distributor_id=distributor_id,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
        action_url=action_url,
    )


def retry_notification_delivery(
    db: Session,
    *,
    notification_id: int,
    max_attempts: int = 3,
) -> CustomerNotification:
    """Safely retry delivery for a failed/pending notification without repeating business actions."""
    notif = db.get(CustomerNotification, notification_id)
    if notif is None:
        raise HTTPException(404, "Notification not found")
    if notif.delivery_attempts >= max_attempts and notif.delivery_status == "FAILED":
        raise HTTPException(409, "Maximum delivery retry attempts exhausted")

    notif.delivery_attempts += 1
    notif.delivery_status = "RETRYING"
    pref = get_or_create_preferences(db, notif.recipient_user_id)
    ext_status, ext_err = _attempt_external_channels(notif, pref)
    notif.external_status = ext_status
    if ext_err:
        notif.last_delivery_error = ext_err
        notif.delivery_status = "FAILED"
    else:
        notif.last_delivery_error = None
        ws_sent = (
            dispatch_ws_notification(notif.recipient_user_id, serialize_notification(notif))
            if pref.websocket_enabled
            else False
        )
        notif.delivery_status = "DELIVERED" if ws_sent else "SENT"
    notif.updated_at = utcnow()
    db.commit()
    db.refresh(notif)
    return notif
