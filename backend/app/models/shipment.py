from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Shipment(Base):
    __tablename__ = 'shipments'
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_shipment_quantity'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tracking_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    product_name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int] = mapped_column(Integer)
    origin: Mapped[str] = mapped_column(String(150))
    destination: Mapped[str] = mapped_column(String(150))
    current_location: Mapped[str] = mapped_column(String(150))
    origin_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    origin_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    destination_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    destination_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_coordinates_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), index=True, default='CREATED')
    expected_delivery: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revised_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    inventory_id: Mapped[int | None] = mapped_column(ForeignKey("inventory.id"), nullable=True, index=True)
    shipment_direction: Mapped[str | None] = mapped_column(String(20), nullable=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("customer_orders.id"), nullable=True, index=True)
    origin_warehouse_id: Mapped[int | None] = mapped_column(ForeignKey("warehouses.id"), nullable=True, index=True)
    assigned_driver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    carrier_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    loaded_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    route_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Real GPS opt-in tracking fields (never populated with demo data)
    gps_tracking_active: Mapped[bool] = mapped_column(Boolean, default=False)
    last_gps_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_gps_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_gps_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Replacement shipment linkage
    is_replacement: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    parent_shipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipments.id"), nullable=True, index=True
    )
    disruption_id: Mapped[int | None] = mapped_column(
        ForeignKey("disruption_events.id"), nullable=True, index=True
    )
    recovery_plan_id: Mapped[int | None] = mapped_column(
        ForeignKey("recovery_plan_options.id"), nullable=True, index=True
    )
    backup_sourcing_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("backup_sourcing_requests.id"), nullable=True, index=True
    )
    partner_distributor_id: Mapped[int | None] = mapped_column(
        ForeignKey("partner_distributors.id"), nullable=True, index=True
    )


class ShipmentEvent(Base):
    __tablename__ = 'shipment_events'
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey('shipments.id'), index=True)
    previous_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30))
    location: Mapped[str] = mapped_column(String(150))
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[int] = mapped_column(ForeignKey('users.id'))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    event_type: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    actor_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    manifest_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    receipt_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verification_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    event_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_customer_visible: Mapped[bool] = mapped_column(Boolean, default=True)


class ShipmentLocationHistory(Base):
    __tablename__ = 'shipment_location_history'
    __table_args__ = (
        CheckConstraint('latitude >= -90 AND latitude <= 90', name='ck_gps_lat_range'),
        CheckConstraint('longitude >= -180 AND longitude <= 180', name='ck_gps_lng_range'),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(
        ForeignKey('shipments.id', ondelete='CASCADE'), index=True
    )
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    accuracy_meters: Mapped[float | None] = mapped_column(Float, nullable=True)
    speed_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default='BROWSER_GEOLOCATION')
    recorded_by: Mapped[int] = mapped_column(ForeignKey('users.id'))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
