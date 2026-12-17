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

class ShipmentUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Status
    location: Text150 | None = None
    remarks: str | None = Field(default=None, max_length=500)

class ShipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tracking_id: str
    product_name: str
    quantity: int
    origin: str
    destination: str
    current_location: str
    status: Status
    expected_delivery: datetime | None
    created_at: datetime
    updated_at: datetime
    delivered_at: datetime | None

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
