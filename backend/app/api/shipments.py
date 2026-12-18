from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import current_user, require_permission, writer
from app.db.database import get_db
from app.models.distributors import PartnerDistributor
from app.models.orders import CustomerOrder
from app.models.shipment import Shipment, ShipmentEvent, ShipmentLocationHistory
from app.models.user import User
from app.schemas.shipment import (
    DriverAssignBody,
    EventOut,
    GpsLocationUpdate,
    LoadingConfirmBody,
    LocationHistoryOut,
    ShipmentCreate,
    ShipmentLocationsUpdate,
    ShipmentOut,
    ShipmentUpdate,
    Status,
)
from app.services.tracking import (
    assign_driver_to_shipment,
    confirm_shipment_loading,
    create_shipment,
    ensure_shipment_access,
    find_shipment,
    get_shipment_custody_timeline,
    record_gps_update,
    set_gps_tracking_state,
    update_shipment,
    update_shipment_locations,
)
from app.services.websocket import publish

router = APIRouter(prefix='/api', tags=['Shipments'])


@router.post('/shipments', response_model=ShipmentOut, status_code=201)
def create(
    payload: ShipmentCreate,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
):
    shipment = create_shipment(db, payload, user.id)
    tasks.add_task(publish, 'shipment:created', shipment.tracking_id)
    return shipment


@router.get('/shipments', response_model=list[ShipmentOut])
def list_shipments(
    status: Status | None = None,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    query = select(Shipment)
    if user.role == 'customer':
        my_order_ids = list(
            db.scalars(
                select(CustomerOrder.id).where(CustomerOrder.customer_user_id == user.id)
            ).all()
        )
        if not my_order_ids:
            return []
        query = query.where(Shipment.order_id.in_(my_order_ids))
    elif user.role == 'distributor':
        my_dist_ids = list(
            db.scalars(
                select(PartnerDistributor.id).where(
                    PartnerDistributor.owner_user_id == user.id
                )
            ).all()
        )
        if not my_dist_ids:
            return []
        query = query.where(Shipment.partner_distributor_id.in_(my_dist_ids))
    elif user.role == 'driver':
        query = query.where(Shipment.assigned_driver_id == user.id)
    elif user.role in {'operator', 'viewer'}:
        if user.assigned_warehouse_id is None:
            return []
        query = query.where(Shipment.origin_warehouse_id == user.assigned_warehouse_id)

    if status:
        query = query.where(Shipment.status == status.value)
    return db.scalars(
        query.order_by(Shipment.id.desc()).offset(offset).limit(limit)
    ).all()


@router.get('/shipments/{tracking_id}', response_model=ShipmentOut)
@router.get('/track/{tracking_id}', response_model=ShipmentOut)
def detail(
    tracking_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    shipment = find_shipment(db, tracking_id)
    ensure_shipment_access(db, shipment, user)
    return shipment


@router.post('/shipments/{tracking_id}/assign-driver', response_model=ShipmentOut)
def assign_driver(
    tracking_id: str,
    payload: DriverAssignBody,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission('shipment.assign_driver')),
):
    shipment = assign_driver_to_shipment(db, tracking_id, payload.driver_user_id, user)
    tasks.add_task(publish, 'shipment:updated', shipment.tracking_id)
    return shipment


@router.patch('/shipments/{tracking_id}/status', response_model=ShipmentOut)
def update(
    tracking_id: str,
    payload: ShipmentUpdate,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission('shipment.update_status')),
):
    existing = find_shipment(db, tracking_id)
    ensure_shipment_access(db, existing, user)
    shipment = update_shipment(db, tracking_id, payload, user.id, actor_role=user.role)
    tasks.add_task(publish, 'shipment:updated', shipment.tracking_id)
    return shipment


@router.patch('/shipments/{tracking_id}/locations', response_model=ShipmentOut)
def update_locations(
    tracking_id: str,
    payload: ShipmentLocationsUpdate,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
):
    existing = find_shipment(db, tracking_id)
    ensure_shipment_access(db, existing, user)
    shipment = update_shipment_locations(db, tracking_id, payload, user)
    tasks.add_task(publish, 'shipment:updated', shipment.tracking_id)
    return shipment


@router.post('/shipments/{tracking_id}/gps/start', response_model=ShipmentOut)
def start_gps(
    tracking_id: str,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission('shipment.share_location')),
):
    shipment = set_gps_tracking_state(db, tracking_id, active=True, actor=user)
    tasks.add_task(publish, 'shipment:gps', shipment.tracking_id)
    return shipment


@router.post('/shipments/{tracking_id}/gps/stop', response_model=ShipmentOut)
def stop_gps(
    tracking_id: str,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission('shipment.share_location')),
):
    shipment = set_gps_tracking_state(db, tracking_id, active=False, actor=user)
    tasks.add_task(publish, 'shipment:gps', shipment.tracking_id)
    return shipment


@router.post('/shipments/{tracking_id}/gps', response_model=LocationHistoryOut, status_code=201)
def push_gps(
    tracking_id: str,
    payload: GpsLocationUpdate,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission('shipment.share_location')),
):
    rec = record_gps_update(db, tracking_id, payload, user)
    tasks.add_task(publish, 'shipment:gps', tracking_id)
    return rec


@router.get('/shipments/{tracking_id}/gps/history', response_model=list[LocationHistoryOut])
def get_gps_history(
    tracking_id: str,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    shipment = find_shipment(db, tracking_id)
    ensure_shipment_access(db, shipment, user)
    return db.scalars(
        select(ShipmentLocationHistory)
        .where(ShipmentLocationHistory.shipment_id == shipment.id)
        .order_by(ShipmentLocationHistory.recorded_at.desc())
        .limit(limit)
    ).all()


@router.post('/shipments/{tracking_id}/confirm-loading', response_model=ShipmentOut)
def confirm_loading(
    tracking_id: str,
    payload: LoadingConfirmBody,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission('shipment.update_status')),
):
    shipment = confirm_shipment_loading(db, tracking_id, payload, user)
    tasks.add_task(publish, 'shipment:updated', shipment.tracking_id)
    return shipment


@router.get('/shipments/{tracking_id}/custody', response_model=list[EventOut])
def custody_timeline(
    tracking_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    return get_shipment_custody_timeline(db, tracking_id, user)


@router.get('/shipments/{tracking_id}/history', response_model=list[EventOut])
def history(
    tracking_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    shipment = find_shipment(db, tracking_id)
    ensure_shipment_access(db, shipment, user)
    return db.scalars(
        select(ShipmentEvent)
        .where(ShipmentEvent.shipment_id == shipment.id)
        .order_by(ShipmentEvent.id)
    ).all()


@router.get('/dashboard/stats')
def stats(db: Session = Depends(get_db), user: User = Depends(current_user)):
    counts = dict(
        db.execute(select(Shipment.status, func.count()).group_by(Shipment.status)).all()
    )
    return {
        'total': sum(counts.values()),
        'by_status': {s.value: counts.get(s.value, 0) for s in Status},
    }
