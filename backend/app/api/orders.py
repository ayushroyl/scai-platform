"""Customer Order Management & Live Inventory Availability FastAPI endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import current_user, writer
from app.db.database import get_db
from app.models.inventory import Inventory
from app.models.orders import (
    CustomerDeliveryConfirmation,
    CustomerOrder,
    CustomerOrderItem,
    InventoryReservation,
)
from app.models.product import Product
from app.models.reconciliation import ShipmentReconciliation
from app.models.shipment import Shipment
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.notifications import emit_to_operators
from app.services.orders import (
    cancel_customer_order,
    compute_available_stock,
    create_customer_order,
    update_order_status,
)

router = APIRouter(prefix="/api", tags=["Customer Orders & Inventory Availability"])


class OrderItemRequest(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)


class CreateOrderRequest(BaseModel):
    items: list[OrderItemRequest] = Field(min_length=1)
    warehouse_id: int | None = None
    idempotency_key: str | None = Field(default=None, max_length=56)
    notes: str | None = None
    delivery_address: str | None = Field(default=None, max_length=255)
    delivery_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    delivery_location_source: str | None = Field(default=None, max_length=64)


class DeliveryLocationUpdateRequest(BaseModel):
    delivery_address: str = Field(min_length=3, max_length=255)
    delivery_lat: float = Field(ge=-90.0, le=90.0)
    delivery_lng: float = Field(ge=-180.0, le=180.0)
    delivery_location_source: str = Field(default="CUSTOMER_SELECTED", max_length=64)


class CancelOrderRequest(BaseModel):
    reason: str | None = None


class UpdateOrderStatusRequest(BaseModel):
    status: str


class DeliveryConfirmationRequest(BaseModel):
    shipment_id: int | None = None
    confirmation_status: str = Field(
        pattern="^(CONFIRMED_OK|QUANTITY_DISCREPANCY|DAMAGED_GOODS|INCOMPLETE_DELIVERY)$"
    )
    reported_good_qty: int = Field(default=0, ge=0)
    reported_damaged_qty: int = Field(default=0, ge=0)
    reported_missing_qty: int = Field(default=0, ge=0)
    notes: str | None = Field(default=None, max_length=1000)


def _ensure_order_access(order: CustomerOrder, user: User) -> None:
    if user.role in {"admin", "operator"}:
        return
    if order.customer_user_id == user.id:
        return
    raise HTTPException(403, "You are not authorised to access this order")


def _serialize_order(db: Session, order: CustomerOrder) -> dict[str, Any]:
    products = {
        p.id: p
        for p in db.scalars(
            select(Product).where(Product.id.in_([i.product_id for i in order.items]))
        ).all()
    } if order.items else {}
    wh_map = {w.id: w for w in db.scalars(select(Warehouse)).all()}

    item_ids = [i.id for i in order.items]
    reservations = (
        list(
            db.scalars(
                select(InventoryReservation).where(
                    InventoryReservation.order_item_id.in_(item_ids)
                )
            ).all()
        )
        if item_ids
        else []
    )
    inv_map = (
        {
            inv.id: inv
            for inv in db.scalars(
                select(Inventory).where(
                    Inventory.id.in_([r.inventory_id for r in reservations])
                )
            ).all()
        }
        if reservations
        else {}
    )
    res_by_item: dict[int, list[dict[str, Any]]] = {}
    for res in reservations:
        inv = inv_map.get(res.inventory_id)
        wh = wh_map.get(inv.warehouse_id) if inv else None
        res_by_item.setdefault(res.order_item_id, []).append(
            {
                "reservation_id": res.id,
                "reservation_code": res.reservation_code,
                "inventory_id": res.inventory_id,
                "warehouse_id": inv.warehouse_id if inv else None,
                "warehouse_name": wh.name if wh else None,
                "reserved_qty": res.reserved_qty,
                "status": res.status,
                "created_at": res.created_at.isoformat(),
            }
        )

    items_out = []
    total_ordered = 0
    total_allocated = 0
    total_shortage = 0
    for item in order.items:
        prod = products.get(item.product_id)
        total_ordered += item.ordered_qty
        total_allocated += item.allocated_qty
        total_shortage += item.shortage_qty
        items_out.append(
            {
                "id": item.id,
                "product_id": item.product_id,
                "sku": prod.sku if prod else None,
                "product_name": prod.name if prod else None,
                "ordered_qty": item.ordered_qty,
                "allocated_qty": item.allocated_qty,
                "shortage_qty": item.shortage_qty,
                "unit_price": str(item.unit_price),
                "allocations": res_by_item.get(item.id, []),
            }
        )

    wh_pref = wh_map.get(order.warehouse_id) if order.warehouse_id else None
    return {
        "id": order.id,
        "order_number": order.order_number,
        "customer_user_id": order.customer_user_id,
        "customer_ref": order.customer_ref,
        "warehouse_id": order.warehouse_id,
        "warehouse_name": wh_pref.name if wh_pref else None,
        "status": order.status,
        "cancellation_state": order.cancellation_state,
        "total_amount": str(order.total_amount),
        "total_ordered_qty": total_ordered,
        "total_allocated_qty": total_allocated,
        "total_shortage_qty": total_shortage,
        "original_eta": order.original_eta.isoformat() if order.original_eta else None,
        "updated_eta": order.updated_eta.isoformat() if order.updated_eta else None,
        "eta_revision_reason": order.eta_revision_reason,
        "eta_revised_at": order.eta_revised_at.isoformat() if order.eta_revised_at else None,
        "eta_source": order.eta_source,
        "delivery_address": order.delivery_address,
        "delivery_lat": order.delivery_lat,
        "delivery_lng": order.delivery_lng,
        "delivery_location_source": order.delivery_location_source,
        "notes": order.notes,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
        "items": items_out,
    }


@router.get("/products")
def list_products_catalog(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    products = db.scalars(select(Product).order_by(Product.id.asc())).all()
    inventories = db.scalars(select(Inventory)).all()
    avail_by_prod: dict[int, int] = {}
    for inv in inventories:
        avail_by_prod[inv.product_id] = avail_by_prod.get(inv.product_id, 0) + compute_available_stock(inv)

    return [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "unit": p.unit,
            "unit_cost": str(p.unit_cost),
            "available_stock": avail_by_prod.get(p.id, 0),
        }
        for p in products
    ]


@router.get("/inventory/availability")
def get_inventory_availability(
    product_id: int | None = None,
    warehouse_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    query = select(Inventory)
    if product_id is not None:
        query = query.where(Inventory.product_id == product_id)
    if warehouse_id is not None:
        query = query.where(Inventory.warehouse_id == warehouse_id)
    rows = db.scalars(query.order_by(Inventory.id.asc())).all()
    products = {p.id: p for p in db.scalars(select(Product)).all()}
    warehouses = {w.id: w for w in db.scalars(select(Warehouse)).all()}

    return [
        {
            "inventory_id": inv.id,
            "product_id": inv.product_id,
            "sku": products[inv.product_id].sku if inv.product_id in products else None,
            "product_name": products[inv.product_id].name if inv.product_id in products else None,
            "warehouse_id": inv.warehouse_id,
            "warehouse_name": warehouses[inv.warehouse_id].name if inv.warehouse_id in warehouses else None,
            "on_hand_qty": inv.on_hand_qty,
            "reserved_qty": inv.reserved_qty,
            "damaged_qty": inv.damaged_qty,
            "incoming_qty": inv.incoming_qty,
            "available_stock": compute_available_stock(inv),
            "safety_stock": inv.safety_stock,
            "reorder_point": inv.reorder_point,
            "lead_time_days": inv.lead_time_days,
        }
        for inv in rows
    ]


@router.post("/orders", status_code=201)
def place_customer_order(
    body: CreateOrderRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    if user.role not in {"customer", "operator", "admin"}:
        raise HTTPException(403, "Insufficient permissions to place orders")

    order = create_customer_order(
        db,
        user=user,
        items_payload=[item.model_dump() for item in body.items],
        warehouse_id=body.warehouse_id,
        idempotency_key=body.idempotency_key,
        notes=body.notes,
        delivery_address=body.delivery_address,
        delivery_lat=body.delivery_lat,
        delivery_lng=body.delivery_lng,
        delivery_location_source=body.delivery_location_source,
    )
    return _serialize_order(db, order)


@router.patch("/orders/{order_id}/delivery-location")
def update_order_delivery_location(
    order_id: int,
    body: DeliveryLocationUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    order = db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    _ensure_order_access(order, user)
    if order.status in {"DISPATCHED", "DELIVERED", "CANCELLED"}:
        raise HTTPException(409, f"Cannot change delivery location when order is {order.status}")
    order.delivery_address = body.delivery_address.strip()
    order.delivery_lat = body.delivery_lat
    order.delivery_lng = body.delivery_lng
    order.delivery_location_source = body.delivery_location_source
    db.commit()
    db.refresh(order)
    return _serialize_order(db, order)


@router.get("/orders/my-orders")
def list_my_orders(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    orders = db.scalars(
        select(CustomerOrder)
        .where(CustomerOrder.customer_user_id == user.id)
        .order_by(CustomerOrder.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_serialize_order(db, o) for o in orders]


@router.get("/orders")
def list_all_orders(
    status: str | None = None,
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(CustomerOrder)
    if status:
        query = query.where(CustomerOrder.status == status)
    if search:
        pattern = f"%{search}%"
        query = query.where(
            CustomerOrder.order_number.ilike(pattern)
            | CustomerOrder.customer_ref.ilike(pattern)
        )
    orders = db.scalars(
        query.order_by(CustomerOrder.id.desc()).offset(offset).limit(limit)
    ).all()
    return [_serialize_order(db, o) for o in orders]


class CreateWarehouseRequest(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    name: str = Field(min_length=2, max_length=150)
    location: str = Field(min_length=2, max_length=200)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)


@router.get("/orders/warehouses")
def list_warehouses(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(Warehouse).order_by(Warehouse.id.asc())).all()
    return [
        {
            "id": w.id,
            "code": w.code,
            "name": w.name,
            "location": w.location,
            "latitude": w.latitude,
            "longitude": w.longitude,
        }
        for w in rows
    ]


@router.post("/orders/warehouses", status_code=201)
def create_warehouse(
    body: CreateWarehouseRequest,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    code = body.code.strip().upper()
    existing = db.scalar(select(Warehouse).where(Warehouse.code == code))
    if existing is not None:
        raise HTTPException(409, f"Warehouse code '{code}' already exists")
    wh = Warehouse(
        code=code,
        name=body.name.strip(),
        location=body.location.strip(),
        latitude=body.latitude,
        longitude=body.longitude,
    )
    db.add(wh)
    db.commit()
    db.refresh(wh)
    return {
        "id": wh.id,
        "code": wh.code,
        "name": wh.name,
        "location": wh.location,
        "latitude": wh.latitude,
        "longitude": wh.longitude,
    }


@router.get("/orders/{order_id}")
def get_order_detail(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    order = db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    _ensure_order_access(order, user)
    return _serialize_order(db, order)


@router.get("/orders/{order_id}/allocations")
def get_order_allocations(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    order = db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    _ensure_order_access(order, user)
    serialized = _serialize_order(db, order)
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "items": serialized["items"],
    }


@router.post("/orders/{order_id}/cancel")
def cancel_order_endpoint(
    order_id: int,
    body: CancelOrderRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    if user.role not in {"customer", "operator", "admin"}:
        raise HTTPException(403, "Insufficient permissions to cancel orders")
    order = db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    _ensure_order_access(order, user)
    updated = cancel_customer_order(
        db,
        order=order,
        actor=user,
        reason=body.reason if body else None,
    )
    return _serialize_order(db, updated)


@router.patch("/orders/{order_id}/status")
def patch_order_status(
    order_id: int,
    body: UpdateOrderStatusRequest,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    order = db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    updated = update_order_status(
        db,
        order=order,
        target_status=body.status,
        actor=user,
    )
    return _serialize_order(db, updated)


@router.get("/orders/{order_id}/fulfilment-summary")
def get_order_fulfilment_summary(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    order = db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    _ensure_order_access(order, user)

    shipments = list(
        db.scalars(
            select(Shipment)
            .where(Shipment.order_id == order.id)
            .order_by(Shipment.id.asc())
        ).all()
    )
    shipment_ids = [s.id for s in shipments]
    recons = (
        {
            r.shipment_id: r
            for r in db.scalars(
                select(ShipmentReconciliation).where(
                    ShipmentReconciliation.shipment_id.in_(shipment_ids)
                )
            ).all()
        }
        if shipment_ids
        else {}
    )
    confirmations = list(
        db.scalars(
            select(CustomerDeliveryConfirmation)
            .where(CustomerDeliveryConfirmation.order_id == order.id)
            .order_by(CustomerDeliveryConfirmation.created_at.desc())
        ).all()
    )

    ordered_qty = sum(i.ordered_qty for i in order.items)
    allocated_qty = sum(i.allocated_qty for i in order.items)
    shortage_qty = sum(i.shortage_qty for i in order.items)

    delivered_good_qty = 0
    damaged_qty = 0
    missing_qty = 0
    remaining_qty = 0
    shipment_summaries: list[dict[str, Any]] = []

    for s in shipments:
        rec = recons.get(s.id)
        if rec is not None:
            delivered_good_qty += rec.total_good_received
            damaged_qty += rec.total_damaged_received
            missing_qty += rec.missing_qty
            remaining_qty += rec.remaining_qty
        shipment_summaries.append(
            {
                "id": s.id,
                "tracking_id": s.tracking_id,
                "product_name": s.product_name,
                "quantity": s.quantity,
                "status": s.status,
                "is_replacement": s.is_replacement,
                "parent_shipment_id": s.parent_shipment_id,
                "origin": s.origin,
                "destination": s.destination,
                "current_location": s.current_location,
                "expected_delivery": s.expected_delivery.isoformat() if s.expected_delivery else None,
                "revised_eta": s.revised_eta.isoformat() if s.revised_eta else None,
                "delivered_at": s.delivered_at.isoformat() if s.delivered_at else None,
                "reconciliation": (
                    {
                        "loaded_qty": rec.loaded_qty,
                        "good_received_qty": rec.total_good_received,
                        "damaged_qty": rec.total_damaged_received,
                        "missing_qty": rec.missing_qty,
                        "remaining_qty": rec.remaining_qty,
                        "investigation_status": rec.investigation_status,
                    }
                    if rec is not None
                    else None
                ),
            }
        )

    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "order_status": order.status,
        "ordered_qty": ordered_qty,
        "allocated_qty": allocated_qty,
        "shortage_qty": shortage_qty,
        "delivered_good_qty": delivered_good_qty,
        "damaged_qty": damaged_qty,
        "missing_qty": missing_qty,
        "remaining_qty": remaining_qty,
        "eta_transparency": {
            "original_eta": order.original_eta.isoformat() if order.original_eta else None,
            "updated_eta": order.updated_eta.isoformat() if order.updated_eta else None,
            "eta_revision_reason": order.eta_revision_reason,
            "eta_revised_at": order.eta_revised_at.isoformat() if order.eta_revised_at else None,
            "eta_source": order.eta_source,
            "is_eta_revised": bool(
                order.updated_eta is not None
                and order.original_eta is not None
                and order.updated_eta != order.original_eta
            ),
        },
        "shipments": shipment_summaries,
        "customer_confirmations": [
            {
                "id": c.id,
                "shipment_id": c.shipment_id,
                "confirmation_status": c.confirmation_status,
                "reported_good_qty": c.reported_good_qty,
                "reported_damaged_qty": c.reported_damaged_qty,
                "reported_missing_qty": c.reported_missing_qty,
                "notes": c.notes,
                "discrepancy_flagged": c.discrepancy_flagged,
                "created_at": c.created_at.isoformat(),
            }
            for c in confirmations
        ],
    }


@router.post("/orders/{order_id}/confirm-delivery", status_code=201)
def confirm_order_delivery(
    order_id: int,
    body: DeliveryConfirmationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    if user.role not in {"customer", "operator", "admin"}:
        raise HTTPException(403, "Insufficient permissions to confirm delivery")
    order = db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    _ensure_order_access(order, user)

    if order.status == "CANCELLED":
        raise HTTPException(409, "Cannot confirm delivery for a cancelled order")

    shipment: Shipment | None = None
    recon: ShipmentReconciliation | None = None
    max_qty = sum(i.ordered_qty for i in order.items)
    if body.shipment_id is not None:
        shipment = db.get(Shipment, body.shipment_id)
        if shipment is None or shipment.order_id != order.id:
            raise HTTPException(404, "Shipment not found for this order")
        max_qty = shipment.quantity
        recon = db.scalar(
            select(ShipmentReconciliation).where(
                ShipmentReconciliation.shipment_id == shipment.id
            )
        )

    reported_total = body.reported_good_qty + body.reported_damaged_qty + body.reported_missing_qty
    if max_qty > 0 and reported_total > max_qty:
        raise HTTPException(
            400,
            f"Reported quantities ({reported_total}) cannot exceed expected quantity ({max_qty})",
        )

    existing_dup = db.scalar(
        select(CustomerDeliveryConfirmation).where(
            CustomerDeliveryConfirmation.order_id == order.id,
            CustomerDeliveryConfirmation.shipment_id == body.shipment_id,
            CustomerDeliveryConfirmation.customer_user_id == user.id,
            CustomerDeliveryConfirmation.confirmation_status == body.confirmation_status,
            CustomerDeliveryConfirmation.reported_good_qty == body.reported_good_qty,
            CustomerDeliveryConfirmation.reported_damaged_qty == body.reported_damaged_qty,
            CustomerDeliveryConfirmation.reported_missing_qty == body.reported_missing_qty,
        )
    )
    if existing_dup is not None:
        return {
            "id": existing_dup.id,
            "order_id": existing_dup.order_id,
            "shipment_id": existing_dup.shipment_id,
            "confirmation_status": existing_dup.confirmation_status,
            "reported_good_qty": existing_dup.reported_good_qty,
            "reported_damaged_qty": existing_dup.reported_damaged_qty,
            "reported_missing_qty": existing_dup.reported_missing_qty,
            "notes": existing_dup.notes,
            "discrepancy_flagged": existing_dup.discrepancy_flagged,
            "created_at": existing_dup.created_at.isoformat(),
        }

    discrepancy_flagged = (
        body.confirmation_status != "CONFIRMED_OK"
        or body.reported_damaged_qty > 0
        or body.reported_missing_qty > 0
    )
    if recon is not None and body.reported_good_qty != recon.total_good_received:
        discrepancy_flagged = True

    rec = CustomerDeliveryConfirmation(
        order_id=order.id,
        shipment_id=body.shipment_id,
        customer_user_id=user.id,
        confirmation_status=body.confirmation_status,
        reported_good_qty=body.reported_good_qty,
        reported_damaged_qty=body.reported_damaged_qty,
        reported_missing_qty=body.reported_missing_qty,
        notes=body.notes.strip() if body.notes else None,
        discrepancy_flagged=discrepancy_flagged,
    )
    db.add(rec)
    db.flush()

    if discrepancy_flagged:
        emit_to_operators(
            db,
            event_type="CUSTOMER_DELIVERY_DISCREPANCY",
            title=f"Customer Reported Delivery Discrepancy: #{order.order_number}",
            message=(
                f"Customer reported {body.confirmation_status} on order #{order.order_number} "
                f"(good={body.reported_good_qty}, damaged={body.reported_damaged_qty}, "
                f"missing={body.reported_missing_qty})."
            ),
            base_idempotency_key=f"cust-deliv-disc:{rec.id}",
            order_id=order.id,
            shipment_id=body.shipment_id,
            related_entity_type="CustomerDeliveryConfirmation",
            related_entity_id=rec.id,
            action_url="/reconciliation",
        )

    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "order_id": rec.order_id,
        "shipment_id": rec.shipment_id,
        "confirmation_status": rec.confirmation_status,
        "reported_good_qty": rec.reported_good_qty,
        "reported_damaged_qty": rec.reported_damaged_qty,
        "reported_missing_qty": rec.reported_missing_qty,
        "notes": rec.notes,
        "discrepancy_flagged": rec.discrepancy_flagged,
        "created_at": rec.created_at.isoformat(),
    }
