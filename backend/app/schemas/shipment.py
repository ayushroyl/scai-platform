from datetime import datetime
from enum import Enum
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, AwareDatetime

Text150 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class Status(str, Enum):
    CREATED = 'CREATED'
    DISPATCHED = 'DISPATCHED'
    IN_TRANSIT = 'IN_TRANSIT'
    OUT_FOR_DELIVERY = 'OUT_FOR_DELIVERY'
    ARRIVED = 'ARRIVED'
    DELIVERED = 'DELIVERED'
    DELAYED = 'DELAYED'
    MISSING = 'MISSING'
    CANCELLED = 'CANCELLED'


class ShipmentCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    product_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    quantity: int = Field(gt=0, le=2147483647, strict=True)
    origin: Text150
    destination: Text150
    expected_delivery: AwareDatetime | None = None
    origin_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    origin_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    destination_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    destination_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    location_source: str | None = Field(default=None, max_length=64)
    order_id: int | None = None
    origin_warehouse_id: int | None = None
    assigned_driver_id: int | None = None


class DriverAssignBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    driver_user_id: int | None = None


class LoadingConfirmBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    loaded_qty: int = Field(ge=0, le=2147483647)
    damaged_qty: int = Field(default=0, ge=0, le=2147483647)
    missing_qty: int = Field(default=0, ge=0, le=2147483647)
    location: Text150 | None = None
    remarks: str | None = Field(default=None, max_length=500)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)


class ShipmentUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Status
    location: Text150 | None = None
    remarks: str | None = Field(default=None, max_length=500)


class ShipmentLocationsUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    origin: Text150 | None = None
    destination: Text150 | None = None
    origin_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    origin_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    destination_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    destination_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    location_source: str | None = Field(default='OPERATOR_CONFIRMED', max_length=64)
    revised_eta: AwareDatetime | None = None


class GpsLocationUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy_meters: float | None = Field(default=None, ge=0.0, le=50000.0)
    speed_kmh: float | None = Field(default=None, ge=0.0, le=300.0)
    recorded_at: AwareDatetime | None = None
    source: str = Field(default='BROWSER_GEOLOCATION', max_length=32)


class ShipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tracking_id: str
    product_name: str
    quantity: int
    origin: str
    destination: str
    current_location: str
    origin_lat: float | None = None
    origin_lng: float | None = None
    destination_lat: float | None = None
    destination_lng: float | None = None
    location_source: str | None = None
    is_coordinates_verified: bool = False
    status: Status
    expected_delivery: datetime | None
    revised_eta: datetime | None = None
    created_at: datetime
    updated_at: datetime
    delivered_at: datetime | None
    order_id: int | None = None
    origin_warehouse_id: int | None = None
    assigned_driver_id: int | None = None
    gps_tracking_active: bool = False
    last_gps_lat: float | None = None
    last_gps_lng: float | None = None
    last_gps_at: datetime | None = None
    is_replacement: bool = False
    parent_shipment_id: int | None = None
    disruption_id: int | None = None
    recovery_plan_id: int | None = None
    backup_sourcing_request_id: int | None = None
    partner_distributor_id: int | None = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    shipment_id: int
    previous_status: str | None
    new_status: str
    location: str
    remarks: str | None
    updated_by: int
    timestamp: datetime
    event_type: str | None = None
    actor_role: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    manifest_id: int | None = None
    receipt_id: int | None = None
    verification_status: str | None = None
    event_source: str | None = None
    is_customer_visible: bool = True


class LocationHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    shipment_id: int
    latitude: float
    longitude: float
    accuracy_meters: float | None
    speed_kmh: float | None
    source: str
    recorded_at: datetime
