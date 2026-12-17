from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.security import current_user, writer
from app.db.database import get_db
from app.models.user import User
from app.models.shipment import Shipment, ShipmentEvent
from app.schemas.shipment import ShipmentCreate, ShipmentUpdate, ShipmentOut, EventOut, Status
from app.services.tracking import create_shipment, find_shipment, update_shipment
from app.services.websocket import publish

router = APIRouter(prefix='/api', tags=['Shipments'])

@router.post('/shipments', response_model=ShipmentOut, status_code=201)
def create(payload: ShipmentCreate, tasks: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(writer)):
    shipment = create_shipment(db, payload, user.id)
    tasks.add_task(publish, 'shipment:created', shipment.tracking_id)
    return shipment

@router.get('/shipments', response_model=list[ShipmentOut])
def list_shipments(status: Status | None = None, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0), db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = select(Shipment)
    if status:
        query = query.where(Shipment.status == status.value)
    return db.scalars(query.order_by(Shipment.id.desc()).offset(offset).limit(limit)).all()

@router.get('/shipments/{tracking_id}', response_model=ShipmentOut)
@router.get('/track/{tracking_id}', response_model=ShipmentOut)
def detail(tracking_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return find_shipment(db, tracking_id)

@router.patch('/shipments/{tracking_id}/status', response_model=ShipmentOut)
def update(tracking_id: str, payload: ShipmentUpdate, tasks: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(writer)):
    shipment = update_shipment(db, tracking_id, payload, user.id)
    tasks.add_task(publish, 'shipment:updated', shipment.tracking_id)
    return shipment

@router.get('/shipments/{tracking_id}/history', response_model=list[EventOut])
def history(tracking_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    shipment = find_shipment(db, tracking_id)
    return db.scalars(select(ShipmentEvent).where(ShipmentEvent.shipment_id == shipment.id).order_by(ShipmentEvent.id)).all()

@router.get('/dashboard/stats')
def stats(db: Session = Depends(get_db), user: User = Depends(current_user)):
    counts = dict(db.execute(select(Shipment.status, func.count()).group_by(Shipment.status)).all())
    return {'total': sum(counts.values()), 'by_status': {s.value: counts.get(s.value, 0) for s in Status}}
