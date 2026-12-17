from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from app.models.shipment import Shipment, ShipmentEvent, utcnow

TRANSITIONS = {
    'CREATED': {'DISPATCHED', 'CANCELLED'},
    'DISPATCHED': {'IN_TRANSIT', 'DELAYED', 'MISSING', 'CANCELLED'},
    'IN_TRANSIT': {'OUT_FOR_DELIVERY', 'DELAYED', 'MISSING', 'CANCELLED'},
    'OUT_FOR_DELIVERY': {'DELIVERED', 'DELAYED', 'MISSING', 'CANCELLED'},
    'DELAYED': {'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'MISSING', 'CANCELLED'},
    'MISSING': {'IN_TRANSIT', 'CANCELLED'},
    'DELIVERED': set(), 'CANCELLED': set(),
}

def find_shipment(db, tracking_id, lock=False):
    query = select(Shipment).where(Shipment.tracking_id == tracking_id)
    if lock:
        query = query.with_for_update()
    shipment = db.scalar(query)
    if shipment is None:
        raise HTTPException(404, 'Shipment not found')
    return shipment

def create_shipment(db, payload, user_id):
    shipment = Shipment(**payload.model_dump(), tracking_id='SCAI-' + uuid4().hex.upper(), status='CREATED', current_location=payload.origin)
    db.add(shipment)
    db.flush()
    db.add(ShipmentEvent(shipment_id=shipment.id, previous_status=None, new_status='CREATED', location=shipment.origin, updated_by=user_id, remarks='Shipment registered'))
    db.commit()
    db.refresh(shipment)
    return shipment

def update_shipment(db, tracking_id, payload, user_id):
    shipment = find_shipment(db, tracking_id, lock=True)
    previous = shipment.status
    target = payload.status.value
    if previous in {'DELIVERED', 'CANCELLED'} or (target != previous and target not in TRANSITIONS[previous]):
        raise HTTPException(409, 'Invalid shipment status transition')
    if target == previous and not payload.location and not payload.remarks:
        raise HTTPException(400, 'No tracking change supplied')
    shipment.status = target
    if payload.location:
        shipment.current_location = payload.location
    shipment.updated_at = utcnow()
    if target == 'DELIVERED':
        shipment.delivered_at = shipment.updated_at
    db.add(ShipmentEvent(shipment_id=shipment.id, previous_status=previous, new_status=target, location=shipment.current_location, remarks=payload.remarks, updated_by=user_id))
    db.commit()
    db.refresh(shipment)
    return shipment
