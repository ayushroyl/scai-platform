"""Pydantic integration contracts shared across Backend, Agents, and Frontend."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class DemandForecastItem(BaseModel):
    product_id: str
    store_id: str
    forecast_date: str
    forecast_horizon_days: int = Field(ge=1)
    predicted_demand: float = Field(ge=0.0)
    prediction_lower: Optional[float] = Field(default=None, ge=0.0)
    prediction_upper: Optional[float] = Field(default=None, ge=0.0)
    interval_method: Optional[str] = None
    model_name: str
    model_version: str


class ShipmentDelayPrediction(BaseModel):
    shipment_id: str
    delay_probability: float = Field(ge=0.0, le=1.0)
    predicted_delay_flag: bool
    predicted_delay_days: float
    risk_level: Literal["LOW", "MEDIUM", "HIGH"]
    top_risk_factors: list[str] = Field(default_factory=list)
    model_name: str
    model_version: str


class SupplierReliabilityResult(BaseModel):
    supplier_id: str
    supplier_score: float = Field(ge=0.0, le=100.0)
    risk_category: Literal["LOW", "MEDIUM", "HIGH"]
    on_time_delivery_rate: float = Field(ge=0.0, le=1.0)
    average_lead_time_days: float = Field(ge=0.0)
    lead_time_std_days: float = Field(ge=0.0)
    order_fulfilment_rate: float = Field(ge=0.0, le=1.0)
    historical_order_volume: int = Field(ge=0)
    risk_factors: list[str] = Field(default_factory=list)


class InventoryRecommendation(BaseModel):
    product_id: str
    store_id: str
    current_stock_assumption: float = Field(ge=0.0)
    forecast_daily_demand: float = Field(ge=0.0)
    forecast_horizon_demand: float = Field(ge=0.0)
    eoq: float = Field(ge=0.0)
    safety_stock: float = Field(ge=0.0)
    reorder_point: float = Field(ge=0.0)
    recommended_order_quantity: float = Field(ge=0.0)
    abc_class: Literal["A", "B", "C"]
    xyz_class: Literal["X", "Y", "Z"]
    stockout_risk_score: float = Field(ge=0.0, le=1.0)
    stockout_risk_level: Literal["LOW", "MEDIUM", "HIGH"]
    is_synthetic_stock: bool = True


class RouteStop(BaseModel):
    node_id: str
    location_name: str
    demand_units: float = Field(ge=0.0)
    arrival_time_min: Optional[int] = None


class OptimisedRouteResult(BaseModel):
    vehicle_id: str
    stops: list[RouteStop]
    total_distance_km: float = Field(ge=0.0)
    total_load_units: float = Field(ge=0.0)
    route_cost: float = Field(ge=0.0)


class AnomalyDetectionResult(BaseModel):
    entity_id: str
    entity_type: str
    anomaly_detected: bool
    anomaly_type: str
    severity: Literal["LOW", "MEDIUM", "HIGH"]
    anomaly_score: float
    detector_consensus: int = Field(ge=0)
    supporting_features: dict[str, Any] = Field(default_factory=dict)
