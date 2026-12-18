"""SQLAlchemy models for partner distributors, distributor inventory, and backup sourcing."""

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


class PartnerDistributor(Base):
    __tablename__ = "partner_distributors"
    __table_args__ = (
        CheckConstraint(
            "partnership_status IN ('PENDING_VERIFICATION','ACTIVE','PROBATION','INACTIVE','SUSPENDED','REJECTED')",
            name="ck_distributor_partnership_status",
        ),
        CheckConstraint(
            "reliability_score >= 0 AND reliability_score <= 1",
            name="ck_distributor_reliability_score",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    distributor_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(150))
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    contact_person: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location: Mapped[str] = mapped_column(String(200))
    city_region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    service_coverage: Mapped[str | None] = mapped_column(String(200), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(150), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    partnership_status: Mapped[str] = mapped_column(
        String(24), default="ACTIVE", index=True
    )
    reliability_score: Mapped[float] = mapped_column(Float, default=0.90)
    avg_fulfilment_hours: Mapped[float] = mapped_column(Float, default=24.0)
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    inventories: Mapped[list["DistributorProductInventory"]] = relationship(
        back_populates="distributor", cascade="all, delete-orphan"
    )


class DistributorProductInventory(Base):
    __tablename__ = "distributor_product_inventories"
    __table_args__ = (
        UniqueConstraint("distributor_id", "product_id", name="uq_distributor_product"),
        CheckConstraint("physical_stock >= 0", name="ck_dist_physical_stock"),
        CheckConstraint("reserved_stock >= 0", name="ck_dist_reserved_stock"),
        CheckConstraint("damaged_stock >= 0", name="ck_dist_damaged_stock"),
        CheckConstraint("available_stock >= 0", name="ck_dist_available_stock"),
        CheckConstraint(
            "reserved_stock + damaged_stock <= physical_stock",
            name="ck_dist_stock_bounds",
        ),
        CheckConstraint("daily_capacity >= 0", name="ck_dist_daily_capacity"),
        CheckConstraint("emergency_capacity >= 0", name="ck_dist_emergency_capacity"),
        CheckConstraint("unit_price >= 0", name="ck_dist_unit_price"),
        CheckConstraint("lead_time_days > 0", name="ck_dist_lead_time_days"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    distributor_id: Mapped[int] = mapped_column(
        ForeignKey("partner_distributors.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    physical_stock: Mapped[int] = mapped_column(Integer, default=0)
    reserved_stock: Mapped[int] = mapped_column(Integer, default=0)
    damaged_stock: Mapped[int] = mapped_column(Integer, default=0)
    available_stock: Mapped[int] = mapped_column(Integer, default=0)
    daily_capacity: Mapped[int] = mapped_column(Integer, default=0)
    emergency_capacity: Mapped[int] = mapped_column(Integer, default=0)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    lead_time_days: Mapped[int] = mapped_column(Integer, default=2)
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    distributor: Mapped["PartnerDistributor"] = relationship(
        back_populates="inventories"
    )


class BackupSourcingRequest(Base):
    __tablename__ = "backup_sourcing_requests"
    __table_args__ = (
        CheckConstraint("requested_qty > 0", name="ck_backup_req_qty"),
        CheckConstraint("allocated_qty >= 0", name="ck_backup_alloc_qty"),
        CheckConstraint("allocated_qty <= requested_qty", name="ck_backup_alloc_bounds"),
        CheckConstraint("quoted_unit_price >= 0", name="ck_backup_unit_price"),
        CheckConstraint(
            "status IN ('DRAFT','PENDING','PENDING_APPROVAL','APPROVED','SENT_TO_DISTRIBUTOR',"
            "'ACCEPTED','PARTIALLY_ACCEPTED','REJECTED','EXPIRED','CANCELLED','RESERVED',"
            "'FULFILMENT_IN_PROGRESS','FULFILLED','FAILED')",
            name="ck_backup_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    request_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_orders.id"), nullable=True, index=True
    )
    distributor_inventory_id: Mapped[int] = mapped_column(
        ForeignKey("distributor_product_inventories.id"), index=True
    )
    recommendation_id: Mapped[str | None] = mapped_column(
        ForeignKey("recovery_recommendations.id"), nullable=True, index=True
    )
    requested_qty: Mapped[int] = mapped_column(Integer)
    allocated_qty: Mapped[int] = mapped_column(Integer, default=0)
    quoted_unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    estimated_delivery: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(28), default="PENDING_APPROVAL", index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    responded_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
