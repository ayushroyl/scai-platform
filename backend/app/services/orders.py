"""Transactional Customer Order Management & Multi-Warehouse Inventory Allocation Service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.models.inventory import Inventory, utcnow
from app.services.notifications import emit_notification, emit_to_operators
from app.models.orders import CustomerOrder, CustomerOrderItem, InventoryReservation
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.reservations import reserve_inventory_atomic

ORDER_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"CONFIRMED", "PARTIALLY_ALLOCATED", "FULLY_ALLOCATED", "BACKORDERED", "CANCELLED"},
    "CONFIRMED": {"DISPATCHED", "CANCELLED"},
    "PARTIALLY_ALLOCATED": {"CONFIRMED", "FULLY_ALLOCATED", "DISPATCHED", "CANCELLED"},
    "FULLY_ALLOCATED": {"CONFIRMED", "DISPATCHED", "CANCELLED"},
    "BACKORDERED": {"PARTIALLY_ALLOCATED", "FULLY_ALLOCATED", "CANCELLED"},
    "DISPATCHED": {"DELIVERED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}

CANCELLABLE_STATUSES = {
    "PENDING",
    "CONFIRMED",
    "PARTIALLY_ALLOCATED",
    "FULLY_ALLOCATED",
    "BACKORDERED",
}


def compute_available_stock(inv: Inventory) -> int:
    """Compute physical available stock excluding reserved, damaged, and unreceived incoming stock."""
    if inv.on_hand_qty == 0 and inv.reserved_qty == 0 and inv.damaged_qty == 0:
        return max(0, inv.available_stock)
    return max(0, inv.on_hand_qty - inv.reserved_qty - inv.damaged_qty)


def _record_order_notification(
    db: Session,
    *,
    order: CustomerOrder,
    category: str,
    title: str,
    message: str,
) -> None:
    """Persist and dispatch an order lifecycle notification via the central notification service."""
    if order.customer_user_id is None:
        return
    mapped_event = (
        "ORDER_PARTIALLY_ALLOCATED"
        if "PARTIAL" in category
        else "ORDER_BACKORDERED"
        if "BACKORDER" in category
        else "ORDER_CANCELLED"
        if "CANCEL" in category
        else "ORDER_CONFIRMED"
    )
    emit_notification(
        db,
        recipient_user_id=order.customer_user_id,
        recipient_role="customer",
        event_type=mapped_event,
        category=category,
        title=title,
        message=message,
        idempotency_key=f"order:{order.id}:{mapped_event}:{order.status}",
        order_id=order.id,
        related_entity_type="CustomerOrder",
        related_entity_id=order.id,
        action_url="/orders",
    )
    if mapped_event in {"ORDER_PARTIALLY_ALLOCATED", "ORDER_BACKORDERED"}:
        emit_to_operators(
            db,
            event_type=mapped_event,
            title=f"Order Attention Required: {order.order_number}",
            message=message,
            base_idempotency_key=f"order-op:{order.id}:{mapped_event}",
            related_entity_type="CustomerOrder",
            related_entity_id=order.id,
            action_url="/orders",
        )


def create_customer_order(
    db: Session,
    *,
    user: User,
    items_payload: list[dict[str, Any]],
    warehouse_id: int | None = None,
    idempotency_key: str | None = None,
    notes: str | None = None,
    delivery_address: str | None = None,
    delivery_lat: float | None = None,
    delivery_lng: float | None = None,
    delivery_location_source: str | None = None,
) -> CustomerOrder:
    """Create a customer order and atomically allocate inventory across warehouses."""
    if not items_payload:
        raise HTTPException(400, "Order must contain at least one item")

    # Idempotency check if idempotency_key matches an existing order_number
    if idempotency_key:
        existing = db.scalar(
            select(CustomerOrder).where(CustomerOrder.order_number == f"ORD-{idempotency_key}")
        )
        if existing is not None:
            return existing

    # Validate products and merge duplicate product_ids cleanly
    requested_by_product: dict[int, int] = {}
    for entry in items_payload:
        pid = int(entry["product_id"])
        qty = int(entry["quantity"])
        if qty <= 0:
            raise HTTPException(400, f"Quantity must be positive for product {pid}")
        requested_by_product[pid] = requested_by_product.get(pid, 0) + qty

    products = {
        p.id: p
        for p in db.scalars(
            select(Product).where(Product.id.in_(list(requested_by_product.keys())))
        ).all()
    }
    missing_pids = sorted(set(requested_by_product.keys()) - set(products.keys()))
    if missing_pids:
        raise HTTPException(404, f"Unknown product_id(s): {missing_pids}")

    if warehouse_id is not None and db.get(Warehouse, warehouse_id) is None:
        raise HTTPException(404, f"Warehouse {warehouse_id} not found")

    if (delivery_lat is None) != (delivery_lng is None):
        raise HTTPException(400, "Both delivery_lat and delivery_lng must be provided together")

    order_num = f"ORD-{idempotency_key}" if idempotency_key else f"ORD-{uuid4().hex[:10].upper()}"
    now = utcnow()
    order = CustomerOrder(
        order_number=order_num,
        customer_user_id=user.id,
        customer_ref=user.username,
        warehouse_id=warehouse_id,
        status="PENDING",
        cancellation_state="NONE",
        total_amount=Decimal("0.00"),
        original_eta=now + timedelta(days=3),
        updated_eta=now + timedelta(days=3),
        delivery_address=delivery_address.strip() if delivery_address else None,
        delivery_lat=delivery_lat,
        delivery_lng=delivery_lng,
        delivery_location_source=delivery_location_source,
        notes=notes,
    )
    db.add(order)
    db.flush()

    total_amount = Decimal("0.00")
    total_ordered = 0
    total_allocated = 0

    for pid, ordered_qty in requested_by_product.items():
        product = products[pid]
        unit_price = product.unit_cost if product.unit_cost is not None else Decimal("0.00")
        total_amount += unit_price * Decimal(ordered_qty)
        total_ordered += ordered_qty

        item = CustomerOrderItem(
            order_id=order.id,
            product_id=pid,
            ordered_qty=ordered_qty,
            allocated_qty=0,
            shortage_qty=ordered_qty,
            unit_price=unit_price,
        )
        db.add(item)
        db.flush()

        # Fetch candidate warehouse inventories for this product
        inv_rows = list(
            db.scalars(
                select(Inventory).where(Inventory.product_id == pid)
            ).all()
        )
        # Deterministic ranking: preferred warehouse first, then single-warehouse fit / highest available, then shortest lead time
        inv_rows.sort(
            key=lambda r: (
                0 if (warehouse_id is not None and r.warehouse_id == warehouse_id) else 1,
                0 if compute_available_stock(r) >= ordered_qty else 1,
                -compute_available_stock(r),
                r.lead_time_days,
                r.id,
            )
        )

        remaining_to_allocate = ordered_qty
        allocated_for_item = 0

        for inv in inv_rows:
            if remaining_to_allocate <= 0:
                break
            avail = compute_available_stock(inv)
            if avail <= 0:
                continue
            take = min(remaining_to_allocate, avail)
            try:
                reserve_inventory_atomic(
                    db,
                    inventory_id=inv.id,
                    order_item_id=item.id,
                    quantity=take,
                    idempotency_key=f"{order_num}:P{pid}:INV{inv.id}",
                    created_by=user.id,
                    auto_commit=False,
                )
                allocated_for_item += take
                remaining_to_allocate -= take
            except ValueError:
                # Another concurrent request may have taken part of this stock; continue to next warehouse
                continue

        item.allocated_qty = allocated_for_item
        item.shortage_qty = ordered_qty - allocated_for_item
        total_allocated += allocated_for_item

    order.total_amount = total_amount
    if total_allocated == total_ordered:
        order.status = "FULLY_ALLOCATED"
        notif_cat, notif_title = "ORDER_ALLOCATED", "Order Fully Allocated"
        notif_msg = f"Order {order.order_number} is fully allocated and ready for fulfilment."
    elif total_allocated > 0:
        order.status = "PARTIALLY_ALLOCATED"
        notif_cat, notif_title = "ORDER_PARTIAL_ALLOCATION", "Partial Allocation & Shortage"
        notif_msg = (
            f"Order {order.order_number}: {total_allocated}/{total_ordered} units allocated; "
            f"{total_ordered - total_allocated} units in shortage."
        )
    else:
        order.status = "BACKORDERED"
        notif_cat, notif_title = "ORDER_BACKORDERED", "Order Backordered"
        notif_msg = f"Order {order.order_number} is backordered due to zero available stock."

    _record_order_notification(
        db,
        order=order,
        category=notif_cat,
        title=notif_title,
        message=notif_msg,
    )
    db.commit()
    db.refresh(order)
    return order


def cancel_customer_order(
    db: Session,
    *,
    order: CustomerOrder,
    actor: User,
    reason: str | None = None,
) -> CustomerOrder:
    """Cancel an eligible order and atomically release all ACTIVE inventory reservations."""
    if order.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            409,
            f"Order in status '{order.status}' cannot be cancelled",
        )

    item_ids = [item.id for item in order.items]
    if item_ids:
        active_reservations = list(
            db.scalars(
                select(InventoryReservation).where(
                    InventoryReservation.order_item_id.in_(item_ids),
                    InventoryReservation.status == "ACTIVE",
                )
            ).all()
        )
        for res in active_reservations:
            # Conditional update prevents double-release on concurrent cancel calls
            rel_stmt = (
                update(InventoryReservation)
                .where(
                    InventoryReservation.id == res.id,
                    InventoryReservation.status == "ACTIVE",
                )
                .values(status="RELEASED", updated_at=utcnow())
            )
            rel_result = cast(CursorResult[Any], db.execute(rel_stmt))
            if rel_result.rowcount == 1:
                inv_stmt = (
                    update(Inventory)
                    .where(
                        Inventory.id == res.inventory_id,
                        Inventory.reserved_qty >= res.reserved_qty,
                    )
                    .values(
                        reserved_qty=Inventory.reserved_qty - res.reserved_qty,
                        available_stock=(
                            Inventory.on_hand_qty
                            - (Inventory.reserved_qty - res.reserved_qty)
                            - Inventory.damaged_qty
                        ),
                        updated_at=utcnow(),
                    )
                )
                db.execute(inv_stmt)

    order.status = "CANCELLED"
    order.cancellation_state = "CONFIRMED_CANCELLATION"
    if reason:
        order.notes = f"{order.notes + ' | ' if order.notes else ''}Cancelled by {actor.username}: {reason}"

    _record_order_notification(
        db,
        order=order,
        category="ORDER_CANCELLED",
        title="Order Cancelled",
        message=f"Order {order.order_number} has been cancelled and reserved stock released.",
    )
    db.commit()
    db.refresh(order)
    return order


def update_order_status(
    db: Session,
    *,
    order: CustomerOrder,
    target_status: str,
    actor: User,
) -> CustomerOrder:
    """Validate and apply an operator/admin order status transition."""
    if target_status == order.status:
        return order
    allowed = ORDER_TRANSITIONS.get(order.status, set())
    if target_status not in allowed:
        raise HTTPException(
            409,
            f"Invalid order status transition from '{order.status}' to '{target_status}'",
        )
    if target_status == "CANCELLED":
        return cancel_customer_order(db, order=order, actor=actor, reason="Cancelled via status update")

    order.status = target_status
    _record_order_notification(
        db,
        order=order,
        category="ORDER_STATUS_UPDATED",
        title=f"Order {target_status.replace('_', ' ').title()}",
        message=f"Order {order.order_number} status updated to {target_status}.",
    )
    db.commit()
    db.refresh(order)
    return order
