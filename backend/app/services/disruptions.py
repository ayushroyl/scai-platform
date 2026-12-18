"""Calamity & Disruption Management, Impact Analysis, Recovery Planning & Execution Service."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import networkx as nx  # type: ignore[import-untyped]
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agentic_ai.adapters.routing_adapter import get_routing_adapter
from app.models.distributors import (
    BackupSourcingRequest,
    DistributorProductInventory,
    PartnerDistributor,
)
from app.models.disruptions import (
    DisruptionAuditLog,
    DisruptionEvent,
    RecoveryExecutionRecord,
    RecoveryPlanOption,
)
from app.models.inventory import Inventory, utcnow
from app.services.notifications import emit_notification, emit_to_distributor, emit_to_operators
from app.services.websocket import dispatch_ws_disruption_event
from app.models.orders import CustomerOrder, CustomerOrderItem
from app.models.product import Product
from app.models.shipment import Shipment, ShipmentEvent
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.distributors import (
    compute_distributor_available_stock,
    discover_backup_distributors,
)
from app.services.orders import compute_available_stock
from app.services.reservations import reserve_distributor_stock_atomic

SUPPORTED_DISRUPTION_TYPES = {
    # Transportation
    "Flood",
    "Landslide",
    "Road closure",
    "Accident",
    "Vehicle breakdown",
    "Fire",
    "Severe weather",
    "Transportation strike",
    "Port or warehouse closure",
    "Theft",
    "Other operational disruption",
    # Shipment & cargo
    "Cargo damaged",
    "Goods missing",
    "Partial shipment loss",
    "Shipment delayed",
    "Shipment rejected",
    "Unexpected delivery failure",
    # Supply-side
    "Supplier unavailable",
    "Distributor unable to fulfil",
    "Warehouse unavailable",
    "Inventory shortage",
    "Sudden supplier lead-time increase",
}

DRIVER_INCIDENT_CATEGORIES: dict[str, str] = {
    "FLOOD": "Flood",
    "LANDSLIDE": "Landslide",
    "ACCIDENT": "Accident",
    "ROAD_CLOSURE": "Road closure",
    "FIRE": "Fire",
    "CARGO_DAMAGE": "Cargo damaged",
    "CARGO_LOSS": "Goods missing",
    "THEFT": "Theft",
    "VEHICLE_BREAKDOWN": "Vehicle breakdown",
    "SEVERE_WEATHER": "Severe weather",
    "OTHER": "Other operational disruption",
}

VALID_SEVERITIES: frozenset[str] = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})

DISRUPTION_LIFECYCLE_TRANSITIONS: dict[str, set[str]] = {
    "SUBMITTED": {"ACKNOWLEDGED", "INVESTIGATING", "UNDER_INVESTIGATION", "VERIFIED", "REJECTED"},
    "ACKNOWLEDGED": {"INVESTIGATING", "UNDER_INVESTIGATION", "VERIFIED", "RESOLVED", "REJECTED"},
    "INVESTIGATING": {"VERIFIED", "ANALYSING", "RESOLVED", "CLOSED", "REJECTED"},
    "REPORTED": {"ACKNOWLEDGED", "INVESTIGATING", "UNDER_INVESTIGATION", "VERIFIED", "ANALYSING", "REJECTED"},
    "UNDER_INVESTIGATION": {"VERIFIED", "ANALYSING", "RESOLVED", "CLOSED", "REJECTED"},
    "VERIFIED": {"ANALYSING", "RECOVERY_PLANNING", "RESOLVED", "CLOSED", "REJECTED"},
    "ANALYSING": {"RECOVERY_PLANNING", "AWAITING_APPROVAL", "RESOLVED", "CLOSED", "REJECTED"},
    "RECOVERY_PLANNING": {"AWAITING_APPROVAL", "RECOVERY_APPROVED", "RESOLVED", "CLOSED", "REJECTED"},
    "AWAITING_APPROVAL": {"RECOVERY_APPROVED", "RECOVERY_IN_PROGRESS", "RESOLVED", "CLOSED", "REJECTED"},
    "RECOVERY_APPROVED": {"RECOVERY_IN_PROGRESS", "RESOLVED", "CLOSED", "REJECTED"},
    "RECOVERY_IN_PROGRESS": {"RESOLVED", "CLOSED", "REJECTED"},
    "RESOLVED": {"CLOSED"},
    "CLOSED": set(),
    "REJECTED": set(),
}

EVIDENCE_STORAGE_DIR = Path(__file__).resolve().parents[2] / "var" / "disruption_evidence"
MAX_EVIDENCE_BYTES = 5 * 1024 * 1024
ALLOWED_EVIDENCE_TYPES: dict[str, set[str]] = {
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
    "image/webp": {".webp"},
    "application/pdf": {".pdf"},
}

SCORING_WEIGHTS = {
    "demand_recovered": 0.40,
    "recovery_speed": 0.25,
    "reliability": 0.20,
    "cost_efficiency": 0.15,
}


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def _record_disruption_notification(
    db: Session,
    *,
    order: CustomerOrder | None,
    shipment_id: int | None,
    category: str,
    title: str,
    message: str,
) -> None:
    if order is None or order.customer_user_id is None:
        return
    mapped_event = (
        "RECOVERY_COMPLETED"
        if "COMPLETE" in category
        else "RECOVERY_INITIATED"
        if "RECOVERY" in category
        else "DISRUPTION_AFFECTS_ORDER"
    )
    emit_notification(
        db,
        recipient_user_id=order.customer_user_id,
        recipient_role="customer",
        event_type=mapped_event,
        category="DISRUPTION" if "DISRUPTION" in mapped_event else "RECOVERY",
        title=title,
        message=message,
        idempotency_key=f"disr-cust:{order.id}:{mapped_event}:{shipment_id or 0}",
        order_id=order.id,
        shipment_id=shipment_id,
        related_entity_type="CustomerOrder",
        related_entity_id=order.id,
        action_url="/orders",
    )


def report_disruption(
    db: Session,
    *,
    disruption_type: str,
    title: str,
    description: str | None = None,
    severity_level: str = "MEDIUM",
    source: str = "operator_report",
    affected_location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    shipment_id: int | None = None,
    order_id: int | None = None,
    warehouse_id: int | None = None,
    distributor_id: int | None = None,
    reported_affected_qty: int = 0,
    evidence_reference: str | None = None,
    confidence_level: float | None = None,
    is_synthetic: bool = False,
    idempotency_key: str | None = None,
    actor: User | None = None,
    occurred_at: datetime | None = None,
    estimated_end_at: datetime | None = None,
) -> DisruptionEvent:
    """Create a disruption event idempotently in REPORTED (unverified) state."""
    if disruption_type not in SUPPORTED_DISRUPTION_TYPES:
        raise HTTPException(400, f"Unsupported disruption_type: '{disruption_type}'")
    if reported_affected_qty < 0:
        raise HTTPException(400, "reported_affected_qty cannot be negative")

    if idempotency_key:
        existing = db.scalar(
            select(DisruptionEvent).where(
                DisruptionEvent.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            return existing

    if shipment_id is not None and db.get(Shipment, shipment_id) is None:
        raise HTTPException(404, f"Shipment {shipment_id} not found")
    if order_id is not None and db.get(CustomerOrder, order_id) is None:
        raise HTTPException(404, f"Order {order_id} not found")
    if warehouse_id is not None and db.get(Warehouse, warehouse_id) is None:
        raise HTTPException(404, f"Warehouse {warehouse_id} not found")
    if distributor_id is not None and db.get(PartnerDistributor, distributor_id) is None:
        raise HTTPException(404, f"Distributor {distributor_id} not found")

    event = DisruptionEvent(
        disruption_code=f"DISR-{uuid4().hex[:10].upper()}",
        title=title,
        description=description,
        source=source,
        shipment_id=shipment_id,
        order_id=order_id,
        warehouse_id=warehouse_id,
        distributor_id=distributor_id,
        disruption_type=disruption_type,
        verification_status="REPORTED",
        lifecycle_status="REPORTED",
        severity_level=severity_level,
        affected_location=affected_location,
        latitude=latitude,
        longitude=longitude,
        reported_affected_qty=reported_affected_qty,
        confirmed_damage_qty=0,
        confirmed_missing_qty=0,
        evidence_reference=evidence_reference,
        confidence_level=confidence_level,
        recovery_status="NONE",
        idempotency_key=idempotency_key or f"disr-{uuid4().hex[:12]}",
        is_synthetic=is_synthetic,
        reported_by=actor.id if actor else None,
        occurred_at=occurred_at or utcnow(),
        estimated_end_at=estimated_end_at,
    )
    db.add(event)
    db.flush()

    if order_id is not None:
        ord_obj = db.get(CustomerOrder, order_id)
        _record_disruption_notification(
            db,
            order=ord_obj,
            shipment_id=shipment_id,
            category="POSSIBLE_DELAY",
            title="Potential Disruption Reported",
            message=f"A {disruption_type} disruption ({event.disruption_code}) was reported; under investigation.",
        )

    db.commit()
    db.refresh(event)
    return event


def verify_disruption(
    db: Session,
    *,
    disruption_id: int,
    actor: User,
    confirmed_damage_qty: int = 0,
    confirmed_missing_qty: int = 0,
    evidence_reference: str | None = None,
    severity_level: str | None = None,
) -> DisruptionEvent:
    event = db.get(DisruptionEvent, disruption_id)
    if event is None:
        raise HTTPException(404, "Disruption event not found")
    if event.lifecycle_status in {"CLOSED", "REJECTED", "RESOLVED"}:
        raise HTTPException(409, f"Cannot verify disruption in status '{event.lifecycle_status}'")
    if confirmed_damage_qty < 0 or confirmed_missing_qty < 0:
        raise HTTPException(400, "Confirmed quantities cannot be negative")

    event.verification_status = "CONFIRMED"
    event.lifecycle_status = "VERIFIED"
    event.confirmed_damage_qty = confirmed_damage_qty
    event.confirmed_missing_qty = confirmed_missing_qty
    if evidence_reference:
        event.evidence_reference = evidence_reference
    if severity_level:
        event.severity_level = severity_level
    event.verified_by = actor.id
    event.verified_at = utcnow()
    event.assigned_operator_id = actor.id

    if event.order_id is not None:
        ord_obj = db.get(CustomerOrder, event.order_id)
        _record_disruption_notification(
            db,
            order=ord_obj,
            shipment_id=event.shipment_id,
            category="CONFIRMED_DELAY",
            title="Disruption Verified",
            message=f"Disruption {event.disruption_code} ({event.disruption_type}) verified by operations.",
        )
    emit_to_operators(
        db,
        event_type="DISRUPTION_VERIFIED",
        title=f"Critical Disruption Verified: {event.disruption_code}",
        message=f"{event.disruption_type} disruption ({event.severity_level}) verified for {event.title}.",
        base_idempotency_key=f"disr-ver:{event.id}",
        order_id=event.order_id,
        shipment_id=event.shipment_id,
        disruption_id=event.id,
        related_entity_type="DisruptionEvent",
        related_entity_id=event.id,
        action_url="/disruptions",
    )

    db.commit()
    db.refresh(event)
    return event


def ensure_disruption_access(db: Session, event: DisruptionEvent, user: User) -> None:
    if user.role == "admin":
        return
    if user.role == "driver":
        if event.reported_by == user.id:
            return
        raise HTTPException(403, "Not authorised to access another driver's incident report")
    if user.role == "operator":
        wh_id = event.warehouse_id
        if wh_id is None and event.shipment_id is not None:
            sh = db.get(Shipment, event.shipment_id)
            wh_id = sh.origin_warehouse_id if sh is not None else None
        if user.assigned_warehouse_id is None or wh_id != user.assigned_warehouse_id:
            raise HTTPException(
                403, "Not authorised for disruption incidents outside assigned warehouse scope"
            )
        return
    raise HTTPException(403, "Not authorised to access disruption incidents")


def submit_driver_incident(
    db: Session,
    *,
    actor: User,
    shipment_id: int,
    category: str,
    severity_level: str,
    title: str,
    description: str,
    affected_location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    location_status: str = "MANUAL",
    occurred_at: datetime | None = None,
    cargo_affected: bool = False,
    can_continue: bool = True,
    reported_affected_qty: int = 0,
    is_synthetic: bool = False,
    idempotency_key: str | None = None,
) -> DisruptionEvent:
    """Driver-only calamity/incident reporting with strict assignment & validation checks."""
    if actor.role != "driver":
        raise HTTPException(403, "Only driver accounts may submit driver incident reports")

    cat_key = category.strip().upper()
    disruption_type = DRIVER_INCIDENT_CATEGORIES.get(cat_key)
    if disruption_type is None:
        raise HTTPException(400, f"Invalid incident category: '{category}'")

    sev = severity_level.strip().upper()
    if sev not in VALID_SEVERITIES:
        raise HTTPException(400, f"Invalid severity level: '{severity_level}'")

    if (latitude is None) != (longitude is None):
        raise HTTPException(400, "Both latitude and longitude must be provided together")
    if latitude is not None and not (-90.0 <= latitude <= 90.0):
        raise HTTPException(400, "Latitude must be between -90 and 90")
    if longitude is not None and not (-180.0 <= longitude <= 180.0):
        raise HTTPException(400, "Longitude must be between -180 and 180")
    if reported_affected_qty < 0:
        raise HTTPException(400, "reported_affected_qty cannot be negative")

    now = utcnow()
    occ = occurred_at or now
    if occ.tzinfo is None:
        occ = occ.replace(tzinfo=timezone.utc)
    if occ > now + timedelta(minutes=5):
        raise HTTPException(400, "Incident occurred_at cannot be in the future")
    if occ < now - timedelta(days=30):
        raise HTTPException(400, "Incident occurred_at cannot be older than 30 days")

    if idempotency_key:
        existing = db.scalar(
            select(DisruptionEvent).where(
                DisruptionEvent.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            if existing.reported_by != actor.id:
                raise HTTPException(409, "Idempotency key already used by another report")
            return existing

    shipment = db.get(Shipment, shipment_id)
    if shipment is None:
        raise HTTPException(404, f"Shipment {shipment_id} not found")
    if shipment.assigned_driver_id != actor.id:
        raise HTTPException(
            403, "Driver may only report incidents for shipments assigned to them"
        )
    if shipment.status in {"DELIVERED", "CANCELLED"}:
        raise HTTPException(
            409, f"Cannot report incident for {shipment.status} shipment"
        )

    loc_status = (location_status or "MANUAL").strip().upper()
    if loc_status not in {"GPS", "MANUAL", "UNKNOWN"}:
        raise HTTPException(400, "location_status must be GPS, MANUAL, or UNKNOWN")

    event = DisruptionEvent(
        disruption_code=f"DISR-{uuid4().hex[:10].upper()}",
        title=title.strip(),
        description=description.strip(),
        source="driver_simulated" if is_synthetic else "driver_report",
        shipment_id=shipment.id,
        order_id=shipment.order_id,
        warehouse_id=shipment.origin_warehouse_id,
        disruption_type=disruption_type,
        verification_status="REPORTED",
        lifecycle_status="SUBMITTED",
        severity_level=sev,
        affected_location=(affected_location or "").strip() or (
            "Location unknown/unavailable" if loc_status == "UNKNOWN" else shipment.current_location
        ),
        latitude=latitude,
        longitude=longitude,
        location_status=loc_status,
        cargo_affected=cargo_affected,
        can_continue=can_continue,
        reported_affected_qty=reported_affected_qty,
        confirmed_damage_qty=0,
        confirmed_missing_qty=0,
        recovery_status="NONE",
        idempotency_key=idempotency_key or f"drv-inc-{uuid4().hex[:12]}",
        is_synthetic=is_synthetic,
        reported_by=actor.id,
        occurred_at=occ,
    )
    db.add(event)
    db.flush()

    db.add(
        DisruptionAuditLog(
            disruption_id=event.id,
            previous_status=None,
            new_status="SUBMITTED",
            acting_user_id=actor.id,
            notes=f"Driver {actor.username} reported {cat_key} ({sev}) for {shipment.tracking_id}.",
        )
    )

    priority = "CRITICAL" if sev == "CRITICAL" else ("HIGH" if sev == "HIGH" else "MEDIUM")
    sim_tag = " [SIMULATED]" if is_synthetic else ""
    emit_to_operators(
        db,
        event_type="DISRUPTION_REPORTED",
        category="DISRUPTION",
        priority=priority,
        title=f"Driver Incident{sim_tag}: {event.title}",
        message=(
            f"{actor.username} reported {disruption_type} ({sev}) on shipment "
            f"{shipment.tracking_id} at {event.affected_location}."
        ),
        base_idempotency_key=f"drv-inc-alert:{event.id}",
        order_id=shipment.order_id,
        shipment_id=shipment.id,
        disruption_id=event.id,
        related_entity_type="DisruptionEvent",
        related_entity_id=event.id,
        action_url="/disruptions",
        warehouse_id=shipment.origin_warehouse_id,
        strict_warehouse_scope=True,
    )

    db.commit()
    db.refresh(event)

    dispatch_ws_disruption_event(
        "DISRUPTION_REPORTED",
        disruption_id=event.id,
        warehouse_id=event.warehouse_id,
        tracking_id=shipment.tracking_id,
        severity_level=event.severity_level,
        lifecycle_status=event.lifecycle_status,
    )
    return event


def save_incident_evidence(
    db: Session,
    *,
    disruption_id: int,
    actor: User,
    filename: str,
    content_type: str,
    content: bytes,
) -> DisruptionEvent:
    event = db.get(DisruptionEvent, disruption_id)
    if event is None:
        raise HTTPException(404, "Disruption event not found")
    if actor.role == "driver" and event.reported_by != actor.id:
        raise HTTPException(403, "Not authorised to attach evidence to this incident")
    if actor.role not in {"driver", "operator", "admin"}:
        raise HTTPException(403, "Not authorised to attach evidence")
    if actor.role == "operator":
        ensure_disruption_access(db, event, actor)

    mime = (content_type or "").lower().strip()
    if mime not in ALLOWED_EVIDENCE_TYPES:
        raise HTTPException(400, f"Unsupported evidence MIME type: {mime or 'unknown'}")

    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EVIDENCE_TYPES[mime]:
        raise HTTPException(400, f"File extension '{ext}' does not match MIME type '{mime}'")

    if len(content) == 0:
        raise HTTPException(400, "Evidence file cannot be empty")
    if len(content) > MAX_EVIDENCE_BYTES:
        raise HTTPException(413, "Evidence file exceeds 5 MB limit")

    EVIDENCE_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    storage_key = f"{event.id}_{uuid4().hex}{ext}"
    target = (EVIDENCE_STORAGE_DIR / storage_key).resolve()
    if not target.is_relative_to(EVIDENCE_STORAGE_DIR.resolve()):
        raise HTTPException(400, "Invalid storage path")

    target.write_bytes(content)
    try:
        event.evidence_filename = Path(filename).name[:255]
        event.evidence_mime_type = mime
        event.evidence_size_bytes = len(content)
        event.evidence_storage_key = storage_key
        event.evidence_reference = f"/api/disruptions/{event.id}/evidence"
        db.add(
            DisruptionAuditLog(
                disruption_id=event.id,
                previous_status=event.lifecycle_status,
                new_status=event.lifecycle_status,
                acting_user_id=actor.id,
                notes=f"Attached evidence file '{event.evidence_filename}' ({len(content)} bytes).",
            )
        )
        db.commit()
        db.refresh(event)
    except Exception:
        if target.exists():
            target.unlink(missing_ok=True)
        raise
    return event


def resolve_evidence_path(db: Session, *, disruption_id: int, actor: User) -> tuple[DisruptionEvent, Path]:
    event = db.get(DisruptionEvent, disruption_id)
    if event is None:
        raise HTTPException(404, "Disruption event not found")
    ensure_disruption_access(db, event, actor)
    if not event.evidence_storage_key:
        raise HTTPException(404, "No uploaded evidence file for this incident")
    target = (EVIDENCE_STORAGE_DIR / event.evidence_storage_key).resolve()
    if not target.is_relative_to(EVIDENCE_STORAGE_DIR.resolve()) or not target.is_file():
        raise HTTPException(404, "Evidence file not found on storage")
    return event, target


def transition_disruption_lifecycle(
    db: Session,
    *,
    disruption_id: int,
    target_status: str,
    actor: User,
    resolution_notes: str | None = None,
) -> DisruptionEvent:
    event = db.get(DisruptionEvent, disruption_id)
    if event is None:
        raise HTTPException(404, "Disruption event not found")
    if actor.role == "operator":
        ensure_disruption_access(db, event, actor)

    previous = event.lifecycle_status
    target = target_status.strip().upper()
    allowed = DISRUPTION_LIFECYCLE_TRANSITIONS.get(previous, set())
    if target == previous or target not in allowed:
        raise HTTPException(
            409, f"Invalid incident lifecycle transition: '{previous}' -> '{target}'"
        )

    if target == "ACKNOWLEDGED":
        event.lifecycle_status = "ACKNOWLEDGED"
        event.acknowledged_by = actor.id
        event.acknowledged_at = utcnow()
    elif target == "REJECTED":
        event.lifecycle_status = "REJECTED"
        event.verification_status = "REPORTED"
        event.confirmed_damage_qty = 0
        event.confirmed_missing_qty = 0
    elif target == "RESOLVED":
        event.lifecycle_status = "RESOLVED"
        event.recovery_status = "RESOLVED"
    elif target == "CLOSED":
        event.lifecycle_status = "CLOSED"
    else:
        event.lifecycle_status = target

    if resolution_notes:
        event.resolution_notes = resolution_notes
    event.assigned_operator_id = actor.id

    db.add(
        DisruptionAuditLog(
            disruption_id=event.id,
            previous_status=previous,
            new_status=event.lifecycle_status,
            acting_user_id=actor.id,
            notes=resolution_notes,
        )
    )
    db.commit()
    db.refresh(event)

    sh = db.get(Shipment, event.shipment_id) if event.shipment_id else None
    ws_event = (
        "DISRUPTION_ACKNOWLEDGED"
        if event.lifecycle_status == "ACKNOWLEDGED"
        else "DISRUPTION_STATUS_UPDATED"
    )
    dispatch_ws_disruption_event(
        ws_event,
        disruption_id=event.id,
        warehouse_id=event.warehouse_id,
        tracking_id=sh.tracking_id if sh else None,
        severity_level=event.severity_level,
        lifecycle_status=event.lifecycle_status,
    )
    return event


def analyze_disruption_impact_db(
    db: Session, *, disruption_id: int
) -> dict[str, Any]:
    """Identify affected shipments, orders, products, warehouses & uncertainty using verified DB links."""
    event = db.get(DisruptionEvent, disruption_id)
    if event is None:
        raise HTTPException(404, "Disruption event not found")

    if event.lifecycle_status in {"REPORTED", "UNDER_INVESTIGATION", "VERIFIED"}:
        event.lifecycle_status = "ANALYSING"
        db.commit()
        db.refresh(event)

    affected_shipments_map: dict[int, Shipment] = {}
    affected_orders_map: dict[int, CustomerOrder] = {}
    affected_warehouse_ids: set[int] = set()
    affected_product_ids: set[int] = set()
    evidence_used: list[str] = []
    missing_info: list[str] = []

    if event.shipment_id is not None:
        sh = db.get(Shipment, event.shipment_id)
        if sh is not None:
            affected_shipments_map[sh.id] = sh
            evidence_used.append(f"Direct shipment link: {sh.tracking_id} ({sh.status})")
            if sh.order_id is not None:
                ord_obj = db.get(CustomerOrder, sh.order_id)
                if ord_obj is not None:
                    affected_orders_map[ord_obj.id] = ord_obj
            if sh.origin_warehouse_id is not None:
                affected_warehouse_ids.add(sh.origin_warehouse_id)

    if event.order_id is not None:
        ord_obj = db.get(CustomerOrder, event.order_id)
        if ord_obj is not None:
            affected_orders_map[ord_obj.id] = ord_obj
            evidence_used.append(f"Direct order link: {ord_obj.order_number} ({ord_obj.status})")
            for sh in db.scalars(select(Shipment).where(Shipment.order_id == ord_obj.id)).all():
                affected_shipments_map[sh.id] = sh
            if ord_obj.warehouse_id is not None:
                affected_warehouse_ids.add(ord_obj.warehouse_id)

    if event.warehouse_id is not None:
        wh = db.get(Warehouse, event.warehouse_id)
        if wh is not None:
            affected_warehouse_ids.add(wh.id)
            evidence_used.append(f"Direct warehouse link: {wh.code} ({wh.name})")
            for sh in db.scalars(
                select(Shipment).where(
                    Shipment.origin_warehouse_id == wh.id,
                    Shipment.status.in_(("CREATED", "DISPATCHED", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELAYED")),
                )
            ).all():
                affected_shipments_map[sh.id] = sh

    # Geographical relevance ONLY via verified coordinates (never same-city guessing)
    uncertain_route = False
    if event.latitude is not None and event.longitude is not None:
        for wh in db.scalars(select(Warehouse)).all():
            if wh.latitude is not None and wh.longitude is not None:
                dist_km = _haversine_km(event.latitude, event.longitude, wh.latitude, wh.longitude)
                if dist_km <= 150.0:
                    affected_warehouse_ids.add(wh.id)
                    evidence_used.append(f"Verified proximity ({dist_km} km) to warehouse {wh.code}")
    else:
        uncertain_route = True
        missing_info.append("Route/coordinate information unavailable; geographical impact is uncertain and requires operator review.")

    # Inspect overlapping disruptions on the same shipment(s)
    overlapping_codes: list[str] = []
    if affected_shipments_map:
        others = db.scalars(
            select(DisruptionEvent).where(
                DisruptionEvent.shipment_id.in_(list(affected_shipments_map.keys())),
                DisruptionEvent.id != event.id,
                DisruptionEvent.lifecycle_status.notin_(("CLOSED", "REJECTED", "RESOLVED")),
            )
        ).all()
        overlapping_codes = [o.disruption_code for o in others]

    # Collect affected products & order details
    total_affected_qty = max(
        event.reported_affected_qty,
        event.confirmed_damage_qty + event.confirmed_missing_qty,
    )
    order_details: list[dict[str, Any]] = []
    product_qty_map: dict[int, int] = {}
    for ord_obj in affected_orders_map.values():
        items = list(
            db.scalars(
                select(CustomerOrderItem).where(CustomerOrderItem.order_id == ord_obj.id)
            ).all()
        )
        for it in items:
            affected_product_ids.add(it.product_id)
            product_qty_map[it.product_id] = product_qty_map.get(it.product_id, 0) + it.ordered_qty
            total_affected_qty = max(total_affected_qty, it.ordered_qty)
        order_details.append(
            {
                "order_id": ord_obj.id,
                "order_number": ord_obj.order_number,
                "customer_ref": ord_obj.customer_ref,
                "status": ord_obj.status,
                "cancellation_state": ord_obj.cancellation_state,
                "original_eta": ord_obj.original_eta.isoformat() if ord_obj.original_eta else None,
                "updated_eta": ord_obj.updated_eta.isoformat() if ord_obj.updated_eta else None,
                "items_count": len(items),
                "ordered_qty": sum(i.ordered_qty for i in items),
                "shortage_qty": sum(i.shortage_qty for i in items),
            }
        )

    affected_products: list[dict[str, Any]] = []
    financial_exposure: float | None = 0.0
    missing_price = False
    for pid in sorted(affected_product_ids):
        prod = db.get(Product, pid)
        qty_for_prod = max(product_qty_map.get(pid, 0), event.reported_affected_qty if len(affected_product_ids) == 1 else 0)
        unit_cost = float(prod.unit_cost) if (prod is not None and prod.unit_cost is not None and float(prod.unit_cost) > 0) else None
        if unit_cost is None:
            missing_price = True
        elif financial_exposure is not None:
            financial_exposure += unit_cost * qty_for_prod
        affected_products.append(
            {
                "product_id": pid,
                "sku": prod.sku if prod else None,
                "name": prod.name if prod else f"Product #{pid}",
                "affected_qty": qty_for_prod,
                "unit_cost": unit_cost,
            }
        )
    if not affected_products or missing_price:
        financial_exposure = None
        if not affected_products:
            missing_info.append("No linked order items found; affected product SKUs require operator confirmation.")
        elif missing_price:
            missing_info.append("Reliable unit cost missing for one or more affected products; financial exposure omitted.")

    if event.verification_status != "CONFIRMED":
        cargo_recovery_state = "UNVERIFIED"
    elif not event.can_continue and event.confirmed_damage_qty + event.confirmed_missing_qty >= max(1, total_affected_qty):
        cargo_recovery_state = "LOST"
    elif event.confirmed_damage_qty > 0 or event.confirmed_missing_qty > 0:
        cargo_recovery_state = "PARTIALLY_DAMAGED"
    else:
        cargo_recovery_state = "RECOVERABLE"

    recovery_urgency = (
        "CRITICAL"
        if event.severity_level == "CRITICAL" or not event.can_continue
        else ("HIGH" if event.severity_level == "HIGH" or len(order_details) > 0 else "MEDIUM")
    )
    data_completeness = "INCOMPLETE" if missing_info else "COMPLETE"

    # Build NetworkX dependency graph
    g = nx.DiGraph()
    d_node = f"DISR:{event.disruption_code}"
    g.add_node(d_node, kind="disruption")
    for sh in affected_shipments_map.values():
        s_node = f"SHP:{sh.tracking_id}"
        g.add_edge(d_node, s_node)
        if sh.order_id and sh.order_id in affected_orders_map:
            o_node = f"ORD:{affected_orders_map[sh.order_id].order_number}"
            g.add_edge(s_node, o_node)

    score = (
        len(affected_shipments_map) * 20
        + len(affected_orders_map) * 25
        + (20 if event.severity_level == "CRITICAL" else (12 if event.severity_level == "HIGH" else 5))
        + (15 if event.verification_status == "CONFIRMED" else 5)
    )
    if score >= 75:
        classification = "CRITICAL IMPACT"
    elif score >= 45:
        classification = "HIGH IMPACT"
    elif score >= 20:
        classification = "MODERATE IMPACT"
    else:
        classification = "LOW IMPACT"

    return {
        "disruption_id": event.id,
        "disruption_code": event.disruption_code,
        "impact_classification": classification,
        "impact_score": min(100, score),
        "uncertain_route_impact": uncertain_route,
        "overlapping_disruptions": overlapping_codes,
        "affected_shipments": [
            {
                "id": s.id,
                "tracking_id": s.tracking_id,
                "status": s.status,
                "origin": s.origin,
                "destination": s.destination,
                "quantity": s.quantity,
            }
            for s in affected_shipments_map.values()
        ],
        "affected_orders": order_details,
        "affected_warehouse_ids": sorted(affected_warehouse_ids),
        "affected_product_ids": sorted(affected_product_ids),
        "affected_products": affected_products,
        "estimated_financial_exposure": round(financial_exposure, 2) if financial_exposure is not None else None,
        "recovery_urgency": recovery_urgency,
        "cargo_recovery_state": cargo_recovery_state,
        "data_completeness": data_completeness,
        "total_affected_qty": total_affected_qty,
        "dependency_graph_edges": list(g.edges()),
        "evidence_used": evidence_used,
        "methodology": "Verified DB relational traversal + Haversine proximity (<=150km) + NetworkX dependency graph",
        "data_freshness": "live_operational_db",
        "missing_information": missing_info,
        "confidence": event.confidence_level if event.confidence_level is not None else (0.85 if not uncertain_route else 0.45),
        "recommended_next_action": (
            "Generate & compare recovery plans (backup distributor sourcing, rerouting, or warehouse transfer)."
            if total_affected_qty > 0
            else "Verify disruption scope with operator before initiating recovery."
        ),
    }


def generate_recovery_plans(
    db: Session,
    *,
    disruption_id: int,
    product_id: int | None = None,
    required_qty: int | None = None,
    actor: User | None = None,
) -> list[RecoveryPlanOption]:
    """Generate and rank multiple feasible recovery strategies deterministically."""
    event = db.get(DisruptionEvent, disruption_id)
    if event is None:
        raise HTTPException(404, "Disruption event not found")
    if actor is not None and actor.role == "operator":
        ensure_disruption_access(db, event, actor)

    impact = analyze_disruption_impact_db(db, disruption_id=disruption_id)
    target_qty = required_qty if required_qty is not None else max(1, impact["total_affected_qty"])
    target_pid = product_id or (impact["affected_product_ids"][0] if impact["affected_product_ids"] else None)

    options_data: list[dict[str, Any]] = []

    # Option A: Wait / Monitor original route
    options_data.append(
        {
            "strategy_type": "WAIT_MONITOR",
            "title": "Monitor & Wait for Original Route Clearance",
            "source_distributor_id": None,
            "source_warehouse_id": None,
            "product_id": target_pid,
            "replacement_qty": 0,
            "remaining_shortage_qty": target_qty,
            "estimated_recovery_hours": 72.0,
            "estimated_cost": Decimal("0.00"),
            "reliability_score": 0.60,
            "limitations": ["Does not recover immediate stock shortage if route stays blocked."],
            "rationale": "Zero direct sourcing cost, but exposes orders to prolonged delay.",
        }
    )

    # Option B: Alternative OR-Tools Route (explicitly labelled synthetic if using synthetic scenario)
    try:
        route_res = get_routing_adapter().optimise_routes(n_customers=10, enforce_time_windows=True)
        opt_cost = Decimal(str(round(route_res["optimised"]["total_route_cost"], 2)))
        options_data.append(
            {
                "strategy_type": "REROUTE_OR_TOOLS",
                "title": "Reroute Shipment via OR-Tools Alternative Matrix",
                "source_distributor_id": None,
                "source_warehouse_id": None,
                "product_id": target_pid,
                "replacement_qty": target_qty,
                "remaining_shortage_qty": 0,
                "estimated_recovery_hours": 24.0,
                "estimated_cost": opt_cost,
                "reliability_score": 0.85,
                "limitations": (
                    ["Uses synthetic road-network matrix; not live traffic."]
                    if route_res.get("synthetic_data_used")
                    else []
                ),
                "rationale": f"OR-Tools reroute reduces distance by {route_res['savings']['distance_reduction_pct']}%.",
            }
        )
    except Exception:
        pass

    # Option C/D: Backup Partner Distributor Sourcing (single or partial multi-distributor)
    if target_pid is not None:
        disc = discover_backup_distributors(
            db,
            product_id=target_pid,
            required_qty=target_qty,
            target_lat=event.latitude,
            target_lng=event.longitude,
        )
        if disc["recommended_plan"]:
            top = disc["recommended_plan"][0]
            rec_qty = disc["total_fulfillable_qty"]
            rem_qty = disc["remaining_shortage_qty"]
            total_cost = sum(Decimal(c["estimated_cost"]) for c in disc["recommended_plan"])
            avg_rel = round(
                sum(c["reliability_score"] for c in disc["recommended_plan"])
                / len(disc["recommended_plan"]),
                3,
            )
            options_data.append(
                {
                    "strategy_type": "BACKUP_DISTRIBUTOR_PARTIAL" if rem_qty > 0 or len(disc["recommended_plan"]) > 1 else "BACKUP_DISTRIBUTOR_FULL",
                    "title": (
                        f"Backup Sourcing via {len(disc['recommended_plan'])} Partner Distributor(s)"
                    ),
                    "source_distributor_id": top["distributor_id"],
                    "source_warehouse_id": None,
                    "product_id": target_pid,
                    "replacement_qty": rec_qty,
                    "remaining_shortage_qty": rem_qty,
                    "estimated_recovery_hours": float(max(c["lead_time_days"] for c in disc["recommended_plan"]) * 24),
                    "estimated_cost": total_cost,
                    "reliability_score": avg_rel,
                    "allocations": disc["recommended_plan"],
                    "limitations": top["limitations"] + ([f"Partial recovery only: {rem_qty} units remain uncovered."] if rem_qty > 0 else []),
                    "rationale": f"Recovers {rec_qty}/{target_qty} units from active verified partner(s).",
                }
            )

        # Option E: Inter-Warehouse Transfer from unaffected warehouses
        other_invs = list(
            db.scalars(
                select(Inventory).where(
                    Inventory.product_id == target_pid,
                    Inventory.warehouse_id.notin_(impact["affected_warehouse_ids"] or [-1]),
                )
            ).all()
        )
        best_wh_inv = max(other_invs, key=lambda i: compute_available_stock(i), default=None)
        if best_wh_inv is not None and compute_available_stock(best_wh_inv) > 0:
            wh_avail = compute_available_stock(best_wh_inv)
            xfer_qty = min(target_qty, wh_avail)
            options_data.append(
                {
                    "strategy_type": "WAREHOUSE_TRANSFER",
                    "title": f"Inter-Warehouse Transfer from Warehouse #{best_wh_inv.warehouse_id}",
                    "source_distributor_id": None,
                    "source_warehouse_id": best_wh_inv.warehouse_id,
                    "product_id": target_pid,
                    "replacement_qty": xfer_qty,
                    "remaining_shortage_qty": max(0, target_qty - xfer_qty),
                    "estimated_recovery_hours": float(best_wh_inv.lead_time_days * 24),
                    "estimated_cost": None,
                    "reliability_score": 0.90,
                    "limitations": ["Transfer freight cost unavailable; requires operator confirmation."],
                    "rationale": f"Transfers {xfer_qty} available units from unaffected warehouse.",
                }
            )

        # Option F: Supplier Replenishment fallback when distributor/transfer stock is insufficient or slower
        prod_obj = db.get(Product, target_pid)
        rep_cost = (
            Decimal(str(round(float(prod_obj.unit_cost) * target_qty, 2)))
            if prod_obj is not None and prod_obj.unit_cost is not None and float(prod_obj.unit_cost) > 0
            else None
        )
        options_data.append(
            {
                "strategy_type": "SUPPLIER_REPLENISHMENT",
                "title": f"Supplier Replenishment Order ({target_qty} units)",
                "source_distributor_id": None,
                "source_warehouse_id": None,
                "product_id": target_pid,
                "replacement_qty": target_qty,
                "remaining_shortage_qty": 0,
                "estimated_recovery_hours": 96.0,
                "estimated_cost": rep_cost,
                "reliability_score": 0.80,
                "limitations": [
                    "Standard supplier replenishment lead time (~96h); slower than local backup distributors."
                ]
                + (["Unit cost unavailable; estimated cost omitted."] if rep_cost is None else []),
                "rationale": "Triggers standard supplier purchase replenishment when immediate backup stock is insufficient.",
            }
        )

    # Clear unapproved pending options and insert freshly scored options
    created_plans: list[RecoveryPlanOption] = []
    for opt in options_data:
        rec_ratio = (opt["replacement_qty"] / target_qty) if target_qty > 0 else 0.0
        speed_score = max(0.0, 1.0 - (opt["estimated_recovery_hours"] or 72.0) / 120.0)
        rel_score = float(opt["reliability_score"] or 0.5)
        cost_val = float(opt["estimated_cost"]) if opt["estimated_cost"] is not None else 1000.0
        cost_score = max(0.0, 1.0 - cost_val / 5000.0)
        total_score = round(
            100.0
            * (
                SCORING_WEIGHTS["demand_recovered"] * rec_ratio
                + SCORING_WEIGHTS["recovery_speed"] * speed_score
                + SCORING_WEIGHTS["reliability"] * rel_score
                + SCORING_WEIGHTS["cost_efficiency"] * cost_score
            ),
            2,
        )
        explanation_payload = {
            "why_selected": opt["rationale"],
            "supporting_evidence": [
                f"Demand recovered: {opt['replacement_qty']}/{target_qty} units ({round(rec_ratio * 100, 1)}%)",
                f"Estimated recovery time: {opt['estimated_recovery_hours']}h",
                f"Reliability score: {rel_score}",
            ],
            "trade_offs": opt["limitations"] or ["No material operational trade-offs identified."],
            "unverified_information": (
                ["Incident cargo damage/loss is still UNVERIFIED; confirm before physical replacement."]
                if event.verification_status != "CONFIRMED"
                else []
            ),
            "requires_human_approval": True,
        }
        plan = RecoveryPlanOption(
            plan_code=f"PLAN-{uuid4().hex[:10].upper()}",
            disruption_id=event.id,
            strategy_type=opt["strategy_type"],
            title=opt["title"],
            source_distributor_id=opt["source_distributor_id"],
            source_warehouse_id=opt["source_warehouse_id"],
            product_id=opt["product_id"],
            replacement_qty=opt["replacement_qty"],
            remaining_shortage_qty=opt["remaining_shortage_qty"],
            estimated_recovery_hours=opt["estimated_recovery_hours"],
            estimated_cost=opt["estimated_cost"],
            reliability_score=opt["reliability_score"],
            recovery_score=total_score,
            scoring_weights_json=json.dumps(SCORING_WEIGHTS),
            limitations_json=json.dumps(opt["limitations"]),
            allocations_json=json.dumps(opt.get("allocations")) if opt.get("allocations") else None,
            explanation_json=json.dumps(explanation_payload),
            rationale=opt["rationale"],
            approval_status="PENDING",
        )
        db.add(plan)
        created_plans.append(plan)

    event.lifecycle_status = "AWAITING_APPROVAL"
    event.recovery_status = "PENDING_APPROVAL"
    emit_to_operators(
        db,
        event_type="RECOVERY_PLAN_PENDING",
        title=f"Recovery Plan Awaiting Approval: {event.disruption_code}",
        message=f"{len(created_plans)} recovery plan option(s) generated for {event.title}.",
        base_idempotency_key=f"disr-plans:{event.id}:{len(created_plans)}",
        order_id=event.order_id,
        shipment_id=event.shipment_id,
        disruption_id=event.id,
        related_entity_type="DisruptionEvent",
        related_entity_id=event.id,
        action_url="/disruptions",
        warehouse_id=event.warehouse_id,
        strict_warehouse_scope=event.warehouse_id is not None,
    )
    db.commit()
    for p in created_plans:
        db.refresh(p)
    created_plans.sort(key=lambda x: -x.recovery_score)
    return created_plans


def approve_recovery_plan(
    db: Session, *, plan_id: int, actor: User, reason: str | None = None
) -> RecoveryPlanOption:
    """Atomically approve a recovery plan option (prevents competing duplicate approvals)."""
    plan = db.get(RecoveryPlanOption, plan_id)
    if plan is None:
        raise HTTPException(404, "Recovery plan option not found")
    event = db.get(DisruptionEvent, plan.disruption_id)
    if event is not None and actor.role == "operator":
        ensure_disruption_access(db, event, actor)

    now = utcnow()
    upd = cast(
        CursorResult[Any],
        db.execute(
            update(RecoveryPlanOption)
            .where(
                RecoveryPlanOption.id == plan_id,
                RecoveryPlanOption.approval_status == "PENDING",
            )
            .values(
                approval_status="APPROVED",
                approved_by=actor.id,
                approved_at=now,
                decision_reason=reason,
            )
        ),
    )
    if upd.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Recovery plan has already been decided")

    if event is not None:
        event.lifecycle_status = "RECOVERY_APPROVED"

    db.commit()
    db.refresh(plan)
    return plan


def reject_recovery_plan(
    db: Session, *, plan_id: int, actor: User, reason: str | None = None
) -> RecoveryPlanOption:
    plan = db.get(RecoveryPlanOption, plan_id)
    if plan is None:
        raise HTTPException(404, "Recovery plan option not found")
    event = db.get(DisruptionEvent, plan.disruption_id)
    if event is not None and actor.role == "operator":
        ensure_disruption_access(db, event, actor)
    if plan.approval_status != "PENDING":
        raise HTTPException(409, "Recovery plan has already been decided")
    plan.approval_status = "REJECTED"
    plan.approved_by = actor.id
    plan.approved_at = utcnow()
    plan.decision_reason = reason
    db.commit()
    db.refresh(plan)
    return plan


def execute_recovery_plan(
    db: Session,
    *,
    plan_id: int,
    actor: User,
    idempotency_key: str,
) -> RecoveryExecutionRecord:
    """Execute an APPROVED recovery plan atomically; tracks partial vs complete recovery."""
    existing = db.scalar(
        select(RecoveryExecutionRecord).where(
            RecoveryExecutionRecord.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        return existing

    plan = db.get(RecoveryPlanOption, plan_id)
    if plan is None:
        raise HTTPException(404, "Recovery plan option not found")
    if plan.approval_status != "APPROVED":
        raise HTTPException(409, "Recovery plan must be APPROVED before execution")

    existing_for_plan = db.scalar(
        select(RecoveryExecutionRecord).where(
            RecoveryExecutionRecord.plan_option_id == plan_id
        )
    )
    if existing_for_plan is not None:
        return existing_for_plan

    event = db.get(DisruptionEvent, plan.disruption_id)
    if event is not None and actor.role == "operator":
        ensure_disruption_access(db, event, actor)
    sourcing_req_id: int | None = None
    recovered_qty = plan.replacement_qty
    remaining_qty = plan.remaining_shortage_qty
    reserved_allocations: list[tuple[int, int, int | None]] = []

    if (
        plan.strategy_type.startswith("BACKUP_DISTRIBUTOR")
        and plan.product_id is not None
        and plan.replacement_qty > 0
    ):
        alloc_entries: list[dict[str, Any]] = []
        if plan.allocations_json:
            try:
                parsed = json.loads(plan.allocations_json)
                if isinstance(parsed, list):
                    alloc_entries = parsed
            except Exception:
                alloc_entries = []
        if not alloc_entries and plan.source_distributor_id is not None:
            alloc_entries = [
                {
                    "distributor_id": plan.source_distributor_id,
                    "allocated_qty": plan.replacement_qty,
                }
            ]

        total_taken = 0
        for idx, entry in enumerate(alloc_entries):
            dist_id = int(entry["distributor_id"])
            req_qty = int(
                entry.get("recommended_fulfill_qty") or entry.get("allocated_qty") or 0
            )
            if req_qty <= 0:
                continue
            d_inv = db.scalar(
                select(DistributorProductInventory).where(
                    DistributorProductInventory.distributor_id == dist_id,
                    DistributorProductInventory.product_id == plan.product_id,
                )
            )
            if d_inv is None:
                db.rollback()
                raise HTTPException(409, f"Distributor #{dist_id} inventory unavailable for recovery execution")
            avail = compute_distributor_available_stock(d_inv)
            take = min(req_qty, avail)
            if take <= 0:
                db.rollback()
                raise HTTPException(409, f"Insufficient stock at distributor #{dist_id} for recovery execution")
            sub_idem = f"rec-exec-{idempotency_key}" if idx == 0 else f"rec-exec-{idempotency_key}-{idx}"
            try:
                reserve_distributor_stock_atomic(
                    db,
                    distributor_inventory_id=d_inv.id,
                    quantity=take,
                    idempotency_key=sub_idem,
                    order_id=event.order_id if event else None,
                    quoted_unit_price=d_inv.unit_price,
                    auto_commit=False,
                )
            except ValueError as exc:
                db.rollback()
                raise HTTPException(409, str(exc))
            req_obj = db.scalar(
                select(BackupSourcingRequest).where(
                    BackupSourcingRequest.idempotency_key == sub_idem
                )
            )
            if sourcing_req_id is None and req_obj is not None:
                sourcing_req_id = req_obj.id
            reserved_allocations.append((dist_id, take, req_obj.id if req_obj else None))
            total_taken += take
            emit_to_distributor(
                db,
                distributor_id=dist_id,
                event_type="DISTRIBUTOR_SOURCING_REQUESTED",
                priority="HIGH",
                title=f"Recovery Sourcing Request ({plan.plan_code})",
                message=f"Operator {actor.username} requested {take} units for disruption {event.disruption_code if event else plan.disruption_id}.",
                base_idempotency_key=f"rec-dist-req:{plan.id}:{dist_id}",
                order_id=event.order_id if event else None,
                related_entity_type="BackupSourcingRequest",
                related_entity_id=req_obj.id if req_obj else None,
                action_url="/distributor-portal",
            )

        if total_taken <= 0:
            db.rollback()
            raise HTTPException(409, "Insufficient distributor stock for recovery execution")
        recovered_qty = total_taken
        remaining_qty = max(0, (plan.replacement_qty + plan.remaining_shortage_qty) - total_taken)

    exec_status = "PARTIAL" if remaining_qty > 0 else "COMPLETED"
    replacement_shipment: Shipment | None = None
    if (
        plan.strategy_type.startswith("BACKUP_DISTRIBUTOR")
        and reserved_allocations
        and recovered_qty > 0
    ):
        orig_ship = db.get(Shipment, event.shipment_id) if (event and event.shipment_id) else None
        ord_obj_ref = db.get(CustomerOrder, event.order_id) if (event and event.order_id) else None
        prod_obj = db.get(Product, plan.product_id) if plan.product_id else None
        dest_label = (
            (ord_obj_ref.delivery_address if ord_obj_ref and ord_obj_ref.delivery_address else None)
            or (orig_ship.destination if orig_ship else "Customer Destination")
        )
        d_lat = (
            ord_obj_ref.delivery_lat
            if ord_obj_ref and ord_obj_ref.delivery_lat is not None
            else (orig_ship.destination_lat if orig_ship else None)
        )
        d_lng = (
            ord_obj_ref.delivery_lng
            if ord_obj_ref and ord_obj_ref.delivery_lng is not None
            else (orig_ship.destination_lng if orig_ship else None)
        )
        revised_eta = utcnow() + timedelta(hours=int(plan.estimated_recovery_hours or 24))
        for dist_id, alloc_qty, req_id_item in reserved_allocations:
            dist_obj = db.get(PartnerDistributor, dist_id)
            o_lat = dist_obj.latitude if dist_obj else None
            o_lng = dist_obj.longitude if dist_obj else None
            rep_ship = Shipment(
                tracking_id=f"SCAI-REP-{uuid4().hex[:8].upper()}",
                product_name=prod_obj.name if prod_obj else f"Replacement SKU #{plan.product_id or ''}",
                quantity=alloc_qty,
                origin=dist_obj.location if dist_obj else "Partner Distributor Hub",
                destination=dest_label,
                current_location=dist_obj.location if dist_obj else "Partner Distributor Hub",
                origin_lat=o_lat,
                origin_lng=o_lng,
                destination_lat=d_lat,
                destination_lng=d_lng,
                location_source="PARTNER_DISTRIBUTOR_RECOVERY",
                is_coordinates_verified=all(v is not None for v in (o_lat, o_lng, d_lat, d_lng)),
                status="CREATED",
                expected_delivery=revised_eta,
                revised_eta=revised_eta,
                order_id=event.order_id if event else None,
                is_replacement=True,
                parent_shipment_id=event.shipment_id if event else None,
                disruption_id=plan.disruption_id,
                recovery_plan_id=plan.id,
                backup_sourcing_request_id=req_id_item,
                partner_distributor_id=dist_id,
            )
            db.add(rep_ship)
            db.flush()
            db.add(
                ShipmentEvent(
                    shipment_id=rep_ship.id,
                    previous_status=None,
                    new_status="CREATED",
                    location=rep_ship.origin,
                    remarks=f"Replacement shipment created from approved recovery plan {plan.plan_code}",
                    updated_by=actor.id,
                )
            )
            if replacement_shipment is None:
                replacement_shipment = rep_ship
        if ord_obj_ref is not None:
            ord_obj_ref.updated_eta = revised_eta

    exec_rec = RecoveryExecutionRecord(
        execution_code=f"EXEC-{uuid4().hex[:10].upper()}",
        disruption_id=plan.disruption_id,
        plan_option_id=plan.id,
        status=exec_status,
        recovered_qty=recovered_qty,
        remaining_shortage_qty=remaining_qty,
        sourcing_request_id=sourcing_req_id,
        idempotency_key=idempotency_key,
        executed_by=actor.id,
        notes=f"Executed {plan.strategy_type}: recovered={recovered_qty}, remaining={remaining_qty}",
        completed_at=utcnow(),
    )
    db.add(exec_rec)

    if event is not None:
        event.lifecycle_status = "RECOVERY_IN_PROGRESS" if remaining_qty > 0 else "RESOLVED"
        event.recovery_status = "IN_PROGRESS" if remaining_qty > 0 else "RESOLVED"
        if event.order_id is not None:
            ord_obj = db.get(CustomerOrder, event.order_id)
            _record_disruption_notification(
                db,
                order=ord_obj,
                shipment_id=event.shipment_id,
                category="RECOVERY_COMPLETED" if remaining_qty == 0 else "REVISED_ETA",
                title="Recovery Action Executed",
                message=f"Recovery {exec_rec.execution_code} ({exec_status}): {recovered_qty} units recovered, {remaining_qty} remaining.",
            )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_retry = db.scalar(
            select(RecoveryExecutionRecord).where(
                RecoveryExecutionRecord.idempotency_key == idempotency_key
            )
        )
        if existing_retry is not None:
            return existing_retry
        raise HTTPException(409, "Recovery plan has already been executed")
    db.refresh(exec_rec)
    return exec_rec
