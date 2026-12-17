from datetime import datetime, timezone
from sqlalchemy import String, Integer, DateTime, ForeignKey, CheckConstraint, Text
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
    status: Mapped[str] = mapped_column(String(30), index=True, default='CREATED')
    expected_delivery: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    inventory_id: Mapped[int | None] = mapped_column(ForeignKey("inventory.id"), nullable=True, index=True)
    shipment_direction: Mapped[str | None] = mapped_column(String(20),nullable=True)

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
