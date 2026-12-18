from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.distributors import PartnerDistributor
from app.models.orders import CustomerOrder
from app.models.reconciliation import ShipmentManifest, ShipmentReconciliation
from app.models.shipment import Shipment, ShipmentEvent, ShipmentLocationHistory, utcnow
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.notifications import emit_notification, emit_to_operators

TRANSITIONS = {
    'CREATED': {'DISPATCHED', 'CANCELLED'},
    'DISPATCHED': {'IN_TRANSIT', 'DELAYED', 'MISSING', 'CANCELLED'},
    'IN_TRANSIT': {'OUT_FOR_DELIVERY', 'ARRIVED', 'DELAYED', 'MISSING', 'CANCELLED'},
    'OUT_FOR_DELIVERY': {'ARRIVED', 'DELIVERED', 'DELAYED', 'MISSING', 'CANCELLED'},
    'ARRIVED': {'DELIVERED', 'DELAYED', 'MISSING', 'CANCELLED'},
    'DELAYED': {'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'ARRIVED', 'MISSING', 'CANCELLED'},
    'MISSING': {'IN_TRANSIT', 'ARRIVED', 'CANCELLED'},
    'DELIVERED': set(),
    'CANCELLED': set(),
}


def find_shipment(db: Session, tracking_id: str, lock: bool = False) -> Shipment:
    query = select(Shipment).where(Shipment.tracking_id == tracking_id)
    if lock:
        query = query.with_for_update()
    shipment = db.scalar(query)
    if shipment is None:
        raise HTTPException(404, 'Shipment not found')
    return shipment


def ensure_shipment_access(db: Session, shipment: Shipment, user: User) -> None:
    if user.role == 'admin':
        return
    if user.role in {'operator', 'viewer'}:
        if user.assigned_warehouse_id is None or shipment.origin_warehouse_id != user.assigned_warehouse_id:
            raise HTTPException(403, 'Not authorised for shipments outside assigned warehouse scope')
        return
    if user.role == 'customer':
        if shipment.order_id is not None:
            ord_obj = db.get(CustomerOrder, shipment.order_id)
            if ord_obj is not None and ord_obj.customer_user_id == user.id:
                return
        raise HTTPException(403, 'Not authorised to view this shipment')
    if user.role == 'driver':
        if shipment.assigned_driver_id == user.id:
            return
        raise HTTPException(403, 'Not authorised to access unassigned shipment')
    if user.role == 'distributor':
        if shipment.partner_distributor_id is not None:
            dist = db.get(PartnerDistributor, shipment.partner_distributor_id)
            if dist is not None and dist.owner_user_id == user.id:
                return
        raise HTTPException(403, 'Not authorised to view this shipment')
    raise HTTPException(403, 'Not authorised to view this shipment')


def create_shipment(db: Session, payload, user_id: int) -> Shipment:
    data = payload.model_dump()
    o_lat = data.get('origin_lat')
    o_lng = data.get('origin_lng')
    d_lat = data.get('destination_lat')
    d_lng = data.get('destination_lng')

    # Populate verified coordinates from registered warehouse / customer order if available
    if data.get('origin_warehouse_id') is not None and (o_lat is None or o_lng is None):
        wh = db.get(Warehouse, data['origin_warehouse_id'])
        if wh is not None and wh.latitude is not None and wh.longitude is not None:
            o_lat, o_lng = wh.latitude, wh.longitude
            data['location_source'] = data.get('location_source') or 'WAREHOUSE_VERIFIED'

    if data.get('order_id') is not None and (d_lat is None or d_lng is None):
        ord_obj = db.get(CustomerOrder, data['order_id'])
        if ord_obj is not None and ord_obj.delivery_lat is not None and ord_obj.delivery_lng is not None:
            d_lat, d_lng = ord_obj.delivery_lat, ord_obj.delivery_lng

    if data.get('assigned_driver_id') is not None:
        drv = db.get(User, data['assigned_driver_id'])
        if drv is None or drv.role != 'driver':
            raise HTTPException(400, 'assigned_driver_id must reference a user with driver role')

    verified = all(v is not None for v in (o_lat, o_lng, d_lat, d_lng))
    data['origin_lat'] = o_lat
    data['origin_lng'] = o_lng
    data['destination_lat'] = d_lat
    data['destination_lng'] = d_lng
    data['is_coordinates_verified'] = verified

    shipment = Shipment(
        **data,
        tracking_id='SCAI-' + uuid4().hex[:12].upper(),
        status='CREATED',
        current_location=payload.origin,
    )
    db.add(shipment)
    db.flush()
    db.add(
        ShipmentEvent(
            shipment_id=shipment.id,
            previous_status=None,
            new_status='CREATED',
            location=shipment.origin,
            updated_by=user_id,
            remarks='Shipment registered',
        )
    )
    db.commit()
    db.refresh(shipment)
    return shipment


def update_shipment(
    db: Session,
    tracking_id: str,
    payload,
    user_id: int,
    *,
    actor_role: str | None = None,
) -> Shipment:
    shipment = find_shipment(db, tracking_id, lock=True)
    previous = shipment.status
    target = payload.status.value
    if actor_role == 'driver' and target in {'DELIVERED', 'CANCELLED'}:
        raise HTTPException(
            403,
            'Drivers may report ARRIVED, but cannot complete or cancel a shipment; authorised goods receipt and reconciliation are required.',
        )
    if previous in {'DELIVERED', 'CANCELLED'} or (target != previous and target not in TRANSITIONS[previous]):
        raise HTTPException(409, 'Invalid shipment status transition')
    if target == previous and not payload.location and not payload.remarks:
        raise HTTPException(400, 'No tracking change supplied')
    if target == 'DELIVERED':
        manifests = db.scalars(
            select(ShipmentManifest).where(ShipmentManifest.shipment_id == shipment.id)
        ).all()
        for mf in manifests:
            recon = db.scalar(
                select(ShipmentReconciliation).where(
                    ShipmentReconciliation.manifest_id == mf.id
                )
            )
            if (
                recon is None
                or recon.remaining_qty != 0
                or recon.investigation_status
                not in {
                    'FULLY_RECEIVED',
                    'DISCREPANCY_DETECTED',
                    'UNDER_INVESTIGATION',
                    'RESOLVED',
                    'CLOSED',
                }
            ):
                raise HTTPException(
                    409,
                    'Cannot mark shipment DELIVERED: goods receipt and reconciliation must be finalized first.',
                )
    shipment.status = target
    if payload.location:
        shipment.current_location = payload.location
    shipment.updated_at = utcnow()
    if target == 'DELIVERED':
        shipment.delivered_at = shipment.updated_at
        shipment.gps_tracking_active = False
    elif target == 'CANCELLED':
        shipment.gps_tracking_active = False
    db.add(
        ShipmentEvent(
            shipment_id=shipment.id,
            previous_status=previous,
            new_status=target,
            location=shipment.current_location,
            remarks=payload.remarks,
            updated_by=user_id,
            event_type=target,
            actor_role=actor_role,
            event_source="DRIVER_ACTION" if actor_role == "driver" else "OPERATOR_ACTION",
            verification_status="VERIFIED",
            is_customer_visible=True,
        )
    )
    if target != previous and target in {'DISPATCHED', 'DELAYED', 'DELIVERED', 'MISSING'}:
        ev_map = {
            'DISPATCHED': 'SHIPMENT_DISPATCHED',
            'DELAYED': 'SHIPMENT_DELAYED',
            'DELIVERED': 'SHIPMENT_DELIVERED',
            'MISSING': 'RECONCILIATION_GOODS_MISSING',
        }
        ev_type = ev_map[target]
        msg = (
            f"Shipment {shipment.tracking_id} status changed from {previous} to {target} "
            f"(location: {shipment.current_location})."
        )
        emit_to_operators(
            db,
            event_type=ev_type,
            title=f"Shipment {target.title()}: {shipment.tracking_id}",
            message=msg,
            base_idempotency_key=f"ship:{shipment.id}:{target}",
            shipment_id=shipment.id,
            order_id=shipment.order_id,
            related_entity_type="Shipment",
            related_entity_id=shipment.id,
            action_url="/shipments",
        )
        if shipment.order_id is not None:
            order = db.get(CustomerOrder, shipment.order_id)
            if order is not None and order.customer_user_id is not None:
                eta_note = (
                    f" Estimated delivery: {shipment.revised_eta.strftime('%d %B %Y')}."
                    if shipment.revised_eta is not None
                    else ""
                )
                emit_notification(
                    db,
                    recipient_user_id=order.customer_user_id,
                    recipient_role="customer",
                    event_type=ev_type,
                    category="SHIPMENT",
                    title=f"Shipment {target.title()} Update",
                    message=f"Your order #{order.order_number} shipment {shipment.tracking_id} is now {target}.{eta_note}",
                    idempotency_key=f"ship-cust:{shipment.id}:{target}",
                    order_id=order.id,
                    shipment_id=shipment.id,
                    related_entity_type="CustomerOrder",
                    related_entity_id=order.id,
                    action_url="/customer",
                )
    db.commit()
    db.refresh(shipment)
    return shipment


def update_shipment_locations(
    db: Session, tracking_id: str, payload, actor: User
) -> Shipment:
    shipment = find_shipment(db, tracking_id, lock=True)
    if (payload.origin_lat is None) != (payload.origin_lng is None):
        raise HTTPException(400, "Both origin_lat and origin_lng must be provided together")
    if (payload.destination_lat is None) != (payload.destination_lng is None):
        raise HTTPException(400, "Both destination_lat and destination_lng must be provided together")

    if payload.origin is not None:
        shipment.origin = payload.origin
    if payload.destination is not None:
        shipment.destination = payload.destination
    if payload.origin_lat is not None and payload.origin_lng is not None:
        shipment.origin_lat = payload.origin_lat
        shipment.origin_lng = payload.origin_lng
    if payload.destination_lat is not None and payload.destination_lng is not None:
        shipment.destination_lat = payload.destination_lat
        shipment.destination_lng = payload.destination_lng
    if payload.location_source is not None:
        shipment.location_source = payload.location_source
    if payload.revised_eta is not None:
        shipment.revised_eta = payload.revised_eta

    shipment.is_coordinates_verified = all(
        v is not None
        for v in (
            shipment.origin_lat,
            shipment.origin_lng,
            shipment.destination_lat,
            shipment.destination_lng,
        )
    )
    shipment.updated_at = utcnow()
    db.add(
        ShipmentEvent(
            shipment_id=shipment.id,
            previous_status=shipment.status,
            new_status=shipment.status,
            location=shipment.current_location,
            remarks=f"Locations updated ({shipment.location_source or 'OPERATOR_CONFIRMED'})",
            updated_by=actor.id,
        )
    )
    db.commit()
    db.refresh(shipment)
    return shipment


def assign_driver_to_shipment(
    db: Session, tracking_id: str, driver_user_id: int | None, actor: User
) -> Shipment:
    shipment = find_shipment(db, tracking_id, lock=True)
    if driver_user_id is not None:
        driver = db.get(User, driver_user_id)
        if driver is None or driver.role != 'driver':
            raise HTTPException(400, 'Selected user is not a valid driver account')
        shipment.assigned_driver_id = driver.id
        remark = f"Driver {driver.username} (ID {driver.id}) assigned"
    else:
        shipment.assigned_driver_id = None
        shipment.gps_tracking_active = False
        remark = "Driver assignment cleared"
    shipment.updated_at = utcnow()
    db.add(
        ShipmentEvent(
            shipment_id=shipment.id,
            previous_status=shipment.status,
            new_status=shipment.status,
            location=shipment.current_location,
            remarks=remark,
            updated_by=actor.id,
            event_type="DRIVER_ASSIGNED",
            actor_role=actor.role,
            event_source="OPERATOR_ACTION",
            verification_status="VERIFIED",
            is_customer_visible=True,
        )
    )
    db.commit()
    db.refresh(shipment)
    return shipment


def set_gps_tracking_state(
    db: Session, tracking_id: str, *, active: bool, actor: User
) -> Shipment:
    shipment = find_shipment(db, tracking_id, lock=True)
    ensure_shipment_access(db, shipment, actor)
    if active and shipment.status in {'DELIVERED', 'CANCELLED'}:
        raise HTTPException(409, f"Cannot start GPS tracking for {shipment.status} shipment")
    shipment.gps_tracking_active = active
    shipment.updated_at = utcnow()
    db.add(
        ShipmentEvent(
            shipment_id=shipment.id,
            previous_status=shipment.status,
            new_status=shipment.status,
            location=shipment.current_location,
            remarks="Real GPS tracking enabled by authorised operator" if active else "Real GPS tracking stopped",
            updated_by=actor.id,
        )
    )
    db.commit()
    db.refresh(shipment)
    return shipment


def record_gps_update(
    db: Session, tracking_id: str, payload, actor: User
) -> ShipmentLocationHistory:
    shipment = find_shipment(db, tracking_id, lock=True)
    ensure_shipment_access(db, shipment, actor)
    if shipment.status in {'DELIVERED', 'CANCELLED'}:
        raise HTTPException(409, f"Cannot record GPS update for {shipment.status} shipment")
    if not shipment.gps_tracking_active:
        raise HTTPException(409, "Real GPS tracking is not active for this shipment")

    now = utcnow()
    ts = payload.recorded_at or now
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=now.tzinfo)
    if ts < now - timedelta(minutes=15):
        raise HTTPException(400, "Stale GPS reading rejected (older than 15 minutes)")
    if ts > now + timedelta(minutes=2):
        raise HTTPException(400, "Future-dated GPS reading rejected")

    latest = db.scalar(
        select(ShipmentLocationHistory)
        .where(ShipmentLocationHistory.shipment_id == shipment.id)
        .order_by(ShipmentLocationHistory.recorded_at.desc(), ShipmentLocationHistory.id.desc())
        .limit(1)
    )
    if latest is not None and latest.recorded_at is not None:
        latest_ts = (
            latest.recorded_at
            if latest.recorded_at.tzinfo is not None
            else latest.recorded_at.replace(tzinfo=now.tzinfo)
        )
        if (
            abs(float(latest.latitude) - float(payload.latitude)) < 1e-6
            and abs(float(latest.longitude) - float(payload.longitude)) < 1e-6
            and abs((ts - latest_ts).total_seconds()) < 10.0
        ):
            return latest

    rec = ShipmentLocationHistory(
        shipment_id=shipment.id,
        latitude=float(payload.latitude),
        longitude=float(payload.longitude),
        accuracy_meters=payload.accuracy_meters,
        speed_kmh=payload.speed_kmh,
        source=payload.source,
        recorded_by=actor.id,
        recorded_at=ts,
    )
    db.add(rec)
    shipment.last_gps_lat = rec.latitude
    shipment.last_gps_lng = rec.longitude
    shipment.last_gps_at = rec.recorded_at
    shipment.current_location = f"GPS ({rec.latitude:.4f}, {rec.longitude:.4f})"
    shipment.updated_at = now
    db.commit()
    db.refresh(rec)
    return rec


def confirm_shipment_loading(
    db: Session, tracking_id: str, payload, actor: User
) -> Shipment:
    shipment = find_shipment(db, tracking_id, lock=True)
    ensure_shipment_access(db, shipment, actor)

    existing_loading = db.scalar(
        select(ShipmentEvent)
        .where(
            ShipmentEvent.shipment_id == shipment.id,
            ShipmentEvent.event_type == "LOADING_CONFIRMED",
        )
        .order_by(ShipmentEvent.id.asc())
    )
    is_correction = existing_loading is not None or shipment.status == "DISPATCHED"

    if shipment.status not in {"CREATED", "DISPATCHED"}:
        raise HTTPException(
            409,
            f"Loading confirmation is not permitted when shipment is {shipment.status}",
        )
    if is_correction:
        if actor.role not in {"operator", "admin"}:
            raise HTTPException(
                409,
                "Loading quantities cannot be modified by driver after initial confirmation or dispatch; an authorised operator/admin correction with reason is required.",
            )
        if not payload.remarks or not payload.remarks.strip():
            raise HTTPException(
                400,
                "A correction reason in remarks is required to revise loading quantities.",
            )

    total_accounted = payload.loaded_qty + payload.damaged_qty + payload.missing_qty
    if total_accounted > shipment.quantity:
        raise HTTPException(
            400,
            f"loaded_qty + damaged_qty + missing_qty ({total_accounted}) cannot exceed shipment quantity ({shipment.quantity})",
        )

    loc = payload.location or shipment.current_location
    has_discrepancy = payload.damaged_qty > 0 or payload.missing_qty > 0
    ev_type = "LOADING_CORRECTION" if is_correction else "LOADING_CONFIRMED"
    prefix = "Loading corrected" if is_correction else "Loading confirmed"
    remark_parts = [
        f"{prefix}: good_loaded={payload.loaded_qty}, damaged={payload.damaged_qty}, missing={payload.missing_qty}"
    ]
    if payload.remarks:
        remark_parts.append(payload.remarks.strip())

    shipment.current_location = loc
    shipment.updated_at = utcnow()
    db.add(
        ShipmentEvent(
            shipment_id=shipment.id,
            previous_status=shipment.status,
            new_status=shipment.status,
            location=loc,
            remarks=" | ".join(remark_parts),
            updated_by=actor.id,
            event_type=ev_type,
            actor_role=actor.role,
            latitude=payload.latitude,
            longitude=payload.longitude,
            verification_status="DISCREPANCY_REPORTED" if has_discrepancy else "VERIFIED",
            event_source="DRIVER_ACTION" if actor.role == "driver" else "OPERATOR_ACTION",
            is_customer_visible=True,
        )
    )
    if has_discrepancy:
        emit_to_operators(
            db,
            event_type="LOADING_DISCREPANCY",
            title=f"Pre-Dispatch Loading Discrepancy: {shipment.tracking_id}",
            message=(
                f"{actor.role.title()} {actor.username} reported loading discrepancy on {shipment.tracking_id}: "
                f"loaded={payload.loaded_qty}, damaged={payload.damaged_qty}, missing={payload.missing_qty}."
            ),
            base_idempotency_key=f"load-disc:{shipment.id}:{payload.loaded_qty}:{payload.damaged_qty}:{payload.missing_qty}",
            shipment_id=shipment.id,
            order_id=shipment.order_id,
            related_entity_type="Shipment",
            related_entity_id=shipment.id,
            action_url="/shipments",
        )
    db.commit()
    db.refresh(shipment)
    return shipment


def get_shipment_custody_timeline(
    db: Session, tracking_id: str, actor: User
) -> list[ShipmentEvent]:
    shipment = find_shipment(db, tracking_id)
    ensure_shipment_access(db, shipment, actor)
    query = select(ShipmentEvent).where(ShipmentEvent.shipment_id == shipment.id)
    if actor.role == "customer":
        query = query.where(ShipmentEvent.is_customer_visible.is_(True))
    events = list(
        db.scalars(query.order_by(ShipmentEvent.timestamp.asc(), ShipmentEvent.id.asc())).all()
    )
    if actor.role == "customer":
        # Customer-safe projection: never expose internal-only notes/operator remarks verbatim
        safe_events: list[ShipmentEvent] = []
        for ev in events:
            safe_ev = ShipmentEvent(
                id=ev.id,
                shipment_id=ev.shipment_id,
                previous_status=ev.previous_status,
                new_status=ev.new_status,
                location=ev.location,
                remarks=None,
                updated_by=ev.updated_by,
                timestamp=ev.timestamp,
                event_type=ev.event_type or ev.new_status,
                actor_role=ev.actor_role,
                latitude=ev.latitude,
                longitude=ev.longitude,
                manifest_id=ev.manifest_id,
                receipt_id=ev.receipt_id,
                verification_status=ev.verification_status,
                event_source=ev.event_source,
                is_customer_visible=True,
            )
            safe_events.append(safe_ev)
        return safe_events
    return events
