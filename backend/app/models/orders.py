"""SQLAlchemy models for customer orders, line items, stock reservations, and purchase orders."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CustomerOrder(Base):
    __tablename__ = "customer_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','CONFIRMED','PARTIALLY_ALLOCATED','FULLY_ALLOCATED',"
            "'BACKORDERED','CANCELLED','DISPATCHED','DELIVERED')",
            name="ck_customer_order_status",
        ),
        CheckConstraint(
            "cancellation_state IN ('NONE','CANCELLATION_THREAT','CANCELLATION_RISK',"
            "'CANCELLATION_REQUEST','CONFIRMED_CANCELLATION')",
            name="ck_customer_order_cancellation_state",
        ),
        CheckConstraint("total_amount >= 0", name="ck_customer_order_total_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    customer_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    customer_ref: Mapped[str] = mapped_column(String(64), index=True)
    warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(30), default="PENDING", index=True)
    cancellation_state: Mapped[str] = mapped_column(
        String(30), default="NONE", index=True
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    original_eta: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_eta: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    eta_revision_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    eta_revised_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    eta_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    delivery_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    delivery_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    delivery_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    delivery_location_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    items: Mapped[list["CustomerOrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class CustomerOrderItem(Base):
    __tablename__ = "customer_order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "product_id", name="uq_order_product"),
        CheckConstraint("ordered_qty > 0", name="ck_order_item_ordered_qty"),
        CheckConstraint("allocated_qty >= 0", name="ck_order_item_allocated_qty"),
        CheckConstraint("shortage_qty >= 0", name="ck_order_item_shortage_qty"),
        CheckConstraint(
            "allocated_qty + shortage_qty = ordered_qty",
            name="ck_order_item_balance",
        ),
        CheckConstraint("unit_price >= 0", name="ck_order_item_unit_price"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("customer_orders.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    ordered_qty: Mapped[int] = mapped_column(Integer)
    allocated_qty: Mapped[int] = mapped_column(Integer, default=0)
    shortage_qty: Mapped[int] = mapped_column(Integer, default=0)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    order: Mapped["CustomerOrder"] = relationship(back_populates="items")
    reservations: Mapped[list["InventoryReservation"]] = relationship(
        back_populates="order_item", cascade="all, delete-orphan"
    )


class InventoryReservation(Base):
    __tablename__ = "inventory_reservations"
    __table_args__ = (
        CheckConstraint("reserved_qty > 0", name="ck_inv_reservation_qty"),
        CheckConstraint(
            "status IN ('ACTIVE','RELEASED','FULFILLED','CANCELLED')",
            name="ck_inv_reservation_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reservation_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    inventory_id: Mapped[int] = mapped_column(ForeignKey("inventory.id"), index=True)
    order_item_id: Mapped[int] = mapped_column(
        ForeignKey("customer_order_items.id", ondelete="CASCADE"), index=True
    )
    reserved_qty: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    order_item: Mapped["CustomerOrderItem"] = relationship(
        back_populates="reservations"
    )


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint("ordered_qty > 0", name="ck_po_ordered_qty"),
        CheckConstraint("received_qty >= 0", name="ck_po_received_qty"),
        CheckConstraint("received_qty <= ordered_qty", name="ck_po_received_bounds"),
        CheckConstraint("unit_cost >= 0", name="ck_po_unit_cost"),
        CheckConstraint(
            "status IN ('DRAFT','APPROVED','ORDERED','PARTIALLY_RECEIVED','RECEIVED','CANCELLED')",
            name="ck_po_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    po_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), index=True)
    supplier_ref: Mapped[str] = mapped_column(String(80))
    ordered_qty: Mapped[int] = mapped_column(Integer)
    received_qty: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    status: Mapped[str] = mapped_column(String(24), default="DRAFT", index=True)
    expected_arrival: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class CustomerDeliveryConfirmation(Base):
    __tablename__ = "customer_delivery_confirmations"
    __table_args__ = (
        CheckConstraint(
            "confirmation_status IN ('CONFIRMED_OK','QUANTITY_DISCREPANCY','DAMAGED_GOODS','INCOMPLETE_DELIVERY')",
            name="ck_cust_deliv_status",
        ),
        CheckConstraint("reported_good_qty >= 0", name="ck_cust_deliv_good"),
        CheckConstraint("reported_damaged_qty >= 0", name="ck_cust_deliv_dmg"),
        CheckConstraint("reported_missing_qty >= 0", name="ck_cust_deliv_miss"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("customer_orders.id", ondelete="CASCADE"), index=True
    )
    shipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipments.id"), nullable=True, index=True
    )
    customer_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    confirmation_status: Mapped[str] = mapped_column(String(32), index=True)
    reported_good_qty: Mapped[int] = mapped_column(Integer, default=0)
    reported_damaged_qty: Mapped[int] = mapped_column(Integer, default=0)
    reported_missing_qty: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    discrepancy_flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
