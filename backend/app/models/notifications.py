"""SQLAlchemy models for persistent multi-role notifications and user preferences."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CustomerNotification(Base):
    __tablename__ = "customer_notifications"
    __table_args__ = (
        CheckConstraint(
            "priority IN ('LOW','NORMAL','HIGH','CRITICAL')",
            name="ck_notif_priority",
        ),
        CheckConstraint(
            "delivery_status IN ('PENDING','SENT','DELIVERED','FAILED','RETRYING','READ','NOT_CONFIGURED')",
            name="ck_notif_delivery_status",
        ),
        CheckConstraint(
            "delivery_attempts >= 0",
            name="ck_notif_delivery_attempts",
        ),
        Index("ix_notif_recipient_read_created", "recipient_user_id", "is_read", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    recipient_role: Mapped[str] = mapped_column(String(20), index=True)
    event_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(
        String(80), default="SYSTEM_NOTICE", index=True
    )
    category: Mapped[str] = mapped_column(String(50), index=True)
    priority: Mapped[str] = mapped_column(String(20), default="NORMAL", index=True)
    title: Mapped[str] = mapped_column(String(150))
    message: Mapped[str] = mapped_column(Text)
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_orders.id"), nullable=True, index=True
    )
    shipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipments.id"), nullable=True, index=True
    )
    disruption_id: Mapped[int | None] = mapped_column(
        ForeignKey("disruption_events.id"), nullable=True, index=True
    )
    distributor_id: Mapped[int | None] = mapped_column(
        ForeignKey("partner_distributors.id"), nullable=True, index=True
    )
    related_entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    related_entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    channel: Mapped[str] = mapped_column(String(20), default="IN_APP")
    delivery_status: Mapped[str] = mapped_column(
        String(24), default="PENDING", index=True
    )
    delivery_attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_delivery_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_status: Mapped[str] = mapped_column(String(24), default="NOT_CONFIGURED")
    idempotency_key: Mapped[str | None] = mapped_column(
        String(160), unique=True, nullable=True, index=True
    )
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    in_app_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    websocket_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    sms_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    email_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    enabled_categories: Mapped[str] = mapped_column(
        Text,
        default='["ORDER","INVENTORY","SHIPMENT","DISRUPTION","RECONCILIATION","RECOVERY","REPLENISHMENT","DISTRIBUTOR","SYSTEM"]',
    )
    min_priority: Mapped[str] = mapped_column(String(20), default="LOW")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
