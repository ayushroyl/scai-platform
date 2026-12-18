"""SQLAlchemy models for dispatch manifests, multi-product lines, goods receipts, and reconciliation."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ShipmentManifest(Base):
    __tablename__ = "shipment_manifests"
    __table_args__ = (CheckConstraint("loaded_qty > 0", name="ck_manifest_loaded_qty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    manifest_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    shipment_id: Mapped[int] = mapped_column(
        ForeignKey("shipments.id", ondelete="CASCADE"), unique=True, index=True
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_orders.id"), nullable=True, index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id"), nullable=True, index=True
    )
    warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    distributor_id: Mapped[int | None] = mapped_column(
        ForeignKey("partner_distributors.id"), nullable=True, index=True
    )
    purchase_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("purchase_orders.id"), nullable=True, index=True
    )
    expected_qty: Mapped[int] = mapped_column(Integer, default=0)
    loaded_qty: Mapped[int] = mapped_column(Integer)
    unit: Mapped[str] = mapped_column(String(30), default="units")
    batch_lot_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    dispatch_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    carrier_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(24), default="FINALIZED")
    is_finalized: Mapped[bool] = mapped_column(Boolean, default=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True, index=True
    )
    dispatched_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    dispatched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    lines: Mapped[list["ShipmentManifestLine"]] = relationship(
        back_populates="manifest", cascade="all, delete-orphan"
    )
    receipts: Mapped[list["ShipmentReceipt"]] = relationship(
        back_populates="manifest", cascade="all, delete-orphan"
    )


class ShipmentManifestLine(Base):
    __tablename__ = "shipment_manifest_lines"
    __table_args__ = (
        UniqueConstraint("manifest_id", "product_id", name="uq_manifest_product_line"),
        CheckConstraint("loaded_qty > 0", name="ck_manifest_line_loaded"),
        CheckConstraint("expected_qty >= 0", name="ck_manifest_line_expected"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    manifest_id: Mapped[int] = mapped_column(
        ForeignKey("shipment_manifests.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    expected_qty: Mapped[int] = mapped_column(Integer, default=0)
    loaded_qty: Mapped[int] = mapped_column(Integer)
    unit: Mapped[str] = mapped_column(String(30), default="units")
    batch_lot_number: Mapped[str | None] = mapped_column(String(80), nullable=True)

    manifest: Mapped["ShipmentManifest"] = relationship(back_populates="lines")


class ShipmentReceipt(Base):
    __tablename__ = "shipment_receipts"
    __table_args__ = (
        UniqueConstraint(
            "manifest_id", "receipt_sequence", name="uq_manifest_receipt_seq"
        ),
        CheckConstraint("receipt_sequence > 0", name="ck_receipt_sequence"),
        CheckConstraint("good_received_qty >= 0", name="ck_receipt_good_qty"),
        CheckConstraint("damaged_received_qty >= 0", name="ck_receipt_damaged_qty"),
        CheckConstraint("rejected_qty >= 0", name="ck_receipt_rejected_qty"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    manifest_id: Mapped[int] = mapped_column(
        ForeignKey("shipment_manifests.id", ondelete="CASCADE"), index=True
    )
    shipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipments.id"), nullable=True, index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id"), nullable=True, index=True
    )
    receiving_warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    receipt_sequence: Mapped[int] = mapped_column(Integer)
    good_received_qty: Mapped[int] = mapped_column(Integer, default=0)
    damaged_received_qty: Mapped[int] = mapped_column(Integer, default=0)
    rejected_qty: Mapped[int] = mapped_column(Integer, default=0)
    batch_lot_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(24), default="VERIFIED", index=True
    )
    reversed_receipt_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipment_receipts.id"), nullable=True
    )
    received_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    evidence_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True, index=True
    )
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    manifest: Mapped["ShipmentManifest"] = relationship(back_populates="receipts")


class ShipmentReconciliation(Base):
    __tablename__ = "shipment_reconciliations"
    __table_args__ = (
        CheckConstraint("loaded_qty > 0", name="ck_recon_loaded_qty"),
        CheckConstraint("total_good_received >= 0", name="ck_recon_good_qty"),
        CheckConstraint("total_damaged_received >= 0", name="ck_recon_damaged_qty"),
        CheckConstraint("remaining_qty >= 0", name="ck_recon_remaining_qty"),
        CheckConstraint("missing_qty >= 0", name="ck_recon_missing_qty"),
        CheckConstraint(
            "total_good_received + total_damaged_received + remaining_qty + missing_qty = loaded_qty",
            name="ck_recon_balance",
        ),
        CheckConstraint(
            "investigation_status IN ('NONE','DRAFT','DISPATCHED','IN_TRANSIT',"
            "'PARTIAL_RECEIPT_OPEN','PARTIALLY_RECEIVED','FULLY_RECEIVED',"
            "'DISCREPANCY_DETECTED','UNDER_INVESTIGATION','RESOLVED','CLOSED','CANCELLED')",
            name="ck_recon_investigation_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(
        ForeignKey("shipments.id", ondelete="CASCADE"), unique=True, index=True
    )
    manifest_id: Mapped[int] = mapped_column(
        ForeignKey("shipment_manifests.id", ondelete="CASCADE"), unique=True, index=True
    )
    loaded_qty: Mapped[int] = mapped_column(Integer)
    total_good_received: Mapped[int] = mapped_column(Integer, default=0)
    total_damaged_received: Mapped[int] = mapped_column(Integer, default=0)
    remaining_qty: Mapped[int] = mapped_column(Integer)
    missing_qty: Mapped[int] = mapped_column(Integer, default=0)
    investigation_status: Mapped[str] = mapped_column(
        String(30), default="PARTIAL_RECEIPT_OPEN", index=True
    )
    discrepancy_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    severity_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    discrepancy_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    investigation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    root_cause: Mapped[str | None] = mapped_column(String(100), nullable=True)
    disruption_id: Mapped[int | None] = mapped_column(
        ForeignKey("disruption_events.id"), nullable=True, index=True
    )
    assigned_operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    evidence_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    audited_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
