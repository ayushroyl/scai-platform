from datetime import datetime, timezone

from sqlalchemy import (
    String, Integer, ForeignKey,
    DateTime, UniqueConstraint, CheckConstraint
)

from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

def utcnow():
    return datetime.now(timezone.utc)

class Inventory(Base):
    __tablename__ = "inventory"

    __table_args__ = (
        UniqueConstraint(
            "product_id", "warehouse_id",
            name="uq_product_warehouse"
        ),
        CheckConstraint(
            "available_stock >= 0",
            name="ck_available_stock"
        ),
        CheckConstraint(
            "on_hand_qty >= 0",
            name="ck_inventory_on_hand"
        ),
        CheckConstraint(
            "reserved_qty >= 0",
            name="ck_inventory_reserved"
        ),
        CheckConstraint(
            "damaged_qty >= 0",
            name="ck_inventory_damaged"
        ),
        CheckConstraint(
            "incoming_qty >= 0",
            name="ck_inventory_incoming"
        ),
        CheckConstraint(
            "reserved_qty + damaged_qty <= on_hand_qty",
            name="ck_inventory_allocation_bounds"
        ),
        CheckConstraint(
            "safety_stock >= 0",
            name="ck_safety_stock"
        ),
        CheckConstraint(
            "lead_time_days > 0",
            name="ck_lead_time"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), index=True
    )

    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id"), index=True
    )

    on_hand_qty: Mapped[int] = mapped_column(
        Integer, default=0
    )

    reserved_qty: Mapped[int] = mapped_column(
        Integer, default=0
    )

    damaged_qty: Mapped[int] = mapped_column(
        Integer, default=0
    )

    incoming_qty: Mapped[int] = mapped_column(
        Integer, default=0
    )

    available_stock: Mapped[int] = mapped_column(
        Integer, default=0
    )

    reorder_point: Mapped[int] = mapped_column(
        Integer, default=50
    )

    eoq: Mapped[int] = mapped_column(
        Integer, default=100
    )

    safety_stock: Mapped[int] = mapped_column(
        Integer, default=100
    )

    lead_time_days: Mapped[int] = mapped_column(
        Integer, default=7
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow
    )

class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_transaction_quantity"
        ),
        CheckConstraint(
            "transaction_type IN ('IN', 'OUT')",
            name="ck_transaction_type"
        ),
        UniqueConstraint(
            "shipment_id", "transaction_type",
            name="uq_shipment_transaction"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    inventory_id: Mapped[int] = mapped_column(
        ForeignKey("inventory.id"), index=True
    )

    shipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipments.id"), nullable=True
    )

    transaction_type: Mapped[str] = mapped_column(
        String(10)
    )

    quantity: Mapped[int] = mapped_column(Integer)

    reason: Mapped[str | None] = mapped_column(
        String(250), nullable=True
    )

    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        index=True
    )