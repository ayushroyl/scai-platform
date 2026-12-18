"""SQLAlchemy models for intelligent inventory replenishment, PO receipts, and monitoring config."""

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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ReplenishmentRecommendation(Base):
    __tablename__ = "replenishment_recommendations"
    __table_args__ = (
        CheckConstraint("on_hand_qty >= 0", name="ck_rep_on_hand"),
        CheckConstraint("reserved_qty >= 0", name="ck_rep_reserved"),
        CheckConstraint("damaged_qty >= 0", name="ck_rep_damaged"),
        CheckConstraint("available_qty >= 0", name="ck_rep_available"),
        CheckConstraint("eligible_incoming_qty >= 0", name="ck_rep_incoming"),
        CheckConstraint("recommended_qty >= 0", name="ck_rep_recommended_qty"),
        CheckConstraint(
            "status IN ('GENERATED','PENDING_REVIEW','APPROVED','REJECTED',"
            "'PURCHASE_ORDER_CREATED','PARTIALLY_RECEIVED','RECEIVED','CANCELLED','EXPIRED')",
            name="ck_rep_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recommendation_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), index=True)

    on_hand_qty: Mapped[int] = mapped_column(Integer)
    reserved_qty: Mapped[int] = mapped_column(Integer)
    damaged_qty: Mapped[int] = mapped_column(Integer)
    available_qty: Mapped[int] = mapped_column(Integer)
    eligible_incoming_qty: Mapped[int] = mapped_column(Integer, default=0)

    forecast_daily_demand: Mapped[float] = mapped_column(Float, default=0.0)
    forecast_horizon_days: Mapped[int] = mapped_column(Integer, default=7)
    forecast_demand_total: Mapped[float] = mapped_column(Float, default=0.0)
    forecast_source: Mapped[str] = mapped_column(String(100), default="operational_fallback")

    safety_stock: Mapped[int] = mapped_column(Integer, default=0)
    safety_stock_method: Mapped[str] = mapped_column(String(40), default="fallback_policy")
    reorder_point: Mapped[int] = mapped_column(Integer, default=0)
    eoq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recommended_qty: Mapped[int] = mapped_column(Integer, default=0)

    suggested_supplier_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    suggested_distributor_id: Mapped[int | None] = mapped_column(
        ForeignKey("partner_distributors.id"), nullable=True
    )
    estimated_lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    reason: Mapped[str] = mapped_column(Text)
    data_freshness: Mapped[str] = mapped_column(String(80), default="live_operational")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW", index=True)

    purchase_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("purchase_orders.id"), nullable=True, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class PurchaseOrderReceipt(Base):
    __tablename__ = "purchase_order_receipts"
    __table_args__ = (
        CheckConstraint("received_qty >= 0", name="ck_po_rcpt_good"),
        CheckConstraint("damaged_qty >= 0", name="ck_po_rcpt_damaged"),
        CheckConstraint("received_qty + damaged_qty > 0", name="ck_po_rcpt_nonzero"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    purchase_order_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True
    )
    received_qty: Mapped[int] = mapped_column(Integer)
    damaged_qty: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    received_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ReplenishmentConfig(Base):
    __tablename__ = "replenishment_configs"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_period_days: Mapped[int] = mapped_column(Integer, default=7)
    service_level_z: Mapped[float] = mapped_column(Float, default=1.65)
    default_horizon_days: Mapped[int] = mapped_column(Integer, default=14)
    auto_monitor_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_monitored_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_monitor_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
