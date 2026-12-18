"""SQLAlchemy models for operational disruption events, recovery plan options, and executions."""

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


class DisruptionEvent(Base):
    __tablename__ = "disruption_events"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('REPORTED','SUSPECTED','CONFIRMED')",
            name="ck_disruption_verification_status",
        ),
        CheckConstraint(
            "severity_level IN ('LOW','MEDIUM','HIGH','CRITICAL')",
            name="ck_disruption_severity",
        ),
        CheckConstraint(
            "recovery_status IN ('NONE','PENDING_APPROVAL','IN_PROGRESS','RESOLVED')",
            name="ck_disruption_recovery_status",
        ),
        CheckConstraint(
            "lifecycle_status IN ('SUBMITTED','ACKNOWLEDGED','INVESTIGATING',"
            "'REPORTED','UNDER_INVESTIGATION','VERIFIED','ANALYSING',"
            "'RECOVERY_PLANNING','AWAITING_APPROVAL','RECOVERY_APPROVED','RECOVERY_IN_PROGRESS',"
            "'RESOLVED','CLOSED','REJECTED')",
            name="ck_disruption_lifecycle_status",
        ),
        CheckConstraint("reported_affected_qty >= 0", name="ck_disruption_rep_qty"),
        CheckConstraint("confirmed_damage_qty >= 0", name="ck_disruption_dmg_qty"),
        CheckConstraint("confirmed_missing_qty >= 0", name="ck_disruption_miss_qty"),
        CheckConstraint(
            "verification_status = 'CONFIRMED' OR (confirmed_damage_qty = 0 AND confirmed_missing_qty = 0)",
            name="ck_disruption_unconfirmed_no_loss",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    disruption_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200), default="Supply Chain Disruption")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(64), default="operator_report")
    shipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipments.id"), nullable=True, index=True
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_orders.id"), nullable=True, index=True
    )
    warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    distributor_id: Mapped[int | None] = mapped_column(
        ForeignKey("partner_distributors.id"), nullable=True, index=True
    )
    supply_chain_event_id: Mapped[str | None] = mapped_column(
        ForeignKey("supply_chain_events.event_id"), nullable=True, index=True
    )
    disruption_type: Mapped[str] = mapped_column(String(64), index=True)
    verification_status: Mapped[str] = mapped_column(
        String(20), default="REPORTED", index=True
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(30), default="REPORTED", index=True
    )
    severity_level: Mapped[str] = mapped_column(String(20), default="MEDIUM", index=True)
    affected_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    reported_affected_qty: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_damage_qty: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_missing_qty: Mapped[int] = mapped_column(Integer, default=0)
    evidence_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    confidence_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    recovery_status: Mapped[str] = mapped_column(
        String(24), default="NONE", index=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True, index=True
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    reported_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    verified_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assigned_operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    acknowledged_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cargo_affected: Mapped[bool] = mapped_column(Boolean, default=False)
    can_continue: Mapped[bool] = mapped_column(Boolean, default=True)
    location_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    evidence_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence_mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    evidence_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    estimated_end_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class RecoveryPlanOption(Base):
    __tablename__ = "recovery_plan_options"
    __table_args__ = (
        CheckConstraint(
            "approval_status IN ('PENDING','APPROVED','REJECTED')",
            name="ck_rec_plan_approval",
        ),
        CheckConstraint("replacement_qty >= 0", name="ck_rec_plan_rep_qty"),
        CheckConstraint("remaining_shortage_qty >= 0", name="ck_rec_plan_rem_qty"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    disruption_id: Mapped[int] = mapped_column(
        ForeignKey("disruption_events.id", ondelete="CASCADE"), index=True
    )
    strategy_type: Mapped[str] = mapped_column(String(50), index=True)
    title: Mapped[str] = mapped_column(String(200))
    source_distributor_id: Mapped[int | None] = mapped_column(
        ForeignKey("partner_distributors.id"), nullable=True
    )
    source_warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id"), nullable=True
    )
    replacement_qty: Mapped[int] = mapped_column(Integer, default=0)
    remaining_shortage_qty: Mapped[int] = mapped_column(Integer, default=0)
    estimated_recovery_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    reliability_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    recovery_score: Mapped[float] = mapped_column(Float, default=0.0)
    scoring_weights_json: Mapped[str] = mapped_column(Text, default="{}")
    limitations_json: Mapped[str] = mapped_column(Text, default="[]")
    allocations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    rationale: Mapped[str] = mapped_column(Text)
    approval_status: Mapped[str] = mapped_column(
        String(20), default="PENDING", index=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )


class RecoveryExecutionRecord(Base):
    __tablename__ = "recovery_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','IN_PROGRESS','COMPLETED','PARTIAL','FAILED','CANCELLED','ROLLED_BACK')",
            name="ck_rec_exec_status",
        ),
        CheckConstraint("recovered_qty >= 0", name="ck_rec_exec_rec_qty"),
        CheckConstraint("remaining_shortage_qty >= 0", name="ck_rec_exec_rem_qty"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    execution_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    disruption_id: Mapped[int] = mapped_column(
        ForeignKey("disruption_events.id", ondelete="CASCADE"), index=True
    )
    plan_option_id: Mapped[int] = mapped_column(
        ForeignKey("recovery_plan_options.id", ondelete="CASCADE"), unique=True, index=True
    )
    status: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    recovered_qty: Mapped[int] = mapped_column(Integer, default=0)
    remaining_shortage_qty: Mapped[int] = mapped_column(Integer, default=0)
    sourcing_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("backup_sourcing_requests.id"), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    executed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DisruptionAuditLog(Base):
    __tablename__ = "disruption_audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    disruption_id: Mapped[int] = mapped_column(
        ForeignKey("disruption_events.id", ondelete="CASCADE"), index=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), index=True)
    acting_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
