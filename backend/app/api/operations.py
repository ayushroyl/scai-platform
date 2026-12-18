"""Operational & ML Analytics endpoints connecting Inventory, Suppliers, Disruptions, and ML adapters."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import current_user, writer
from app.db.database import get_db
from app.models.agentic import SupplyChainEventRecord
from app.models.inventory import Inventory
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse

router = APIRouter(prefix="/api", tags=["Operations & ML Analytics"])


class InventoryCreateBody(BaseModel):
    sku: str
    name: str
    category: str = "Components"
    warehouse: str
    stock: int
    reorderPoint: int = 100
    leadTimeDays: int = 7


class InventoryUpdateBody(BaseModel):
    stock: int | None = None
    reorderPoint: int | None = None
    leadTimeDays: int | None = None


class DisruptionPatchBody(BaseModel):
    status: str
    resolutionNotes: str | None = None


def _derive_stock_status(stock: int, safety_stock: int) -> str:
    if stock <= 0:
        return "Out of Stock"
    if stock <= safety_stock:
        return "Low Stock"
    return "In Stock"


@router.get("/disruptions")
def list_disruptions(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(SupplyChainEventRecord).order_by(SupplyChainEventRecord.id.desc())
    ).all()
    out: list[dict[str, Any]] = []
    for row in rows:
        payload = json.loads(row.payload_json)
        out.append(
            {
                "id": row.event_id,
                "type": row.event_type.replace("_", " ").title(),
                "affectedShipment": str(
                    payload.get("shipment_id") or payload.get("order_id") or "N/A"
                ),
                "severity": row.severity_hint.title(),
                "location": str(
                    payload.get("store_id") or payload.get("warehouse_id") or row.source
                ),
                "estimatedImpact": (
                    "Simulated disruption event"
                    if row.is_simulated
                    else f"Source: {row.source}"
                ),
                "status": row.disruption_status,
                "suggestedMitigation": "Review workflow recommendations for mitigation options.",
                "resolutionNotes": row.resolution_notes or "",
                "reportedAt": row.created_at.strftime("%Y-%m-%d %H:%M"),
                "isSimulated": row.is_simulated,
            }
        )
    return out


@router.patch("/disruptions/{event_id}")
def update_disruption_status(
    event_id: str,
    body: DisruptionPatchBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    row = db.scalar(
        select(SupplyChainEventRecord).where(SupplyChainEventRecord.event_id == event_id)
    )
    if row is None:
        raise HTTPException(404, f"Disruption '{event_id}' not found")
    row.disruption_status = body.status
    if body.resolutionNotes is not None:
        row.resolution_notes = body.resolutionNotes
    db.commit()
    db.refresh(row)
    return {
        "id": row.event_id,
        "status": row.disruption_status,
        "resolutionNotes": row.resolution_notes or "",
    }


@router.get("/inventory")
def list_inventory(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Inventory, Product, Warehouse)
        .join(Product, Inventory.product_id == Product.id)
        .join(Warehouse, Inventory.warehouse_id == Warehouse.id)
        .order_by(Inventory.id.desc())
    ).all()
    return [
        {
            "id": str(inv.id),
            "sku": prod.sku,
            "name": prod.name,
            "category": prod.category,
            "warehouse": wh.name,
            "stock": inv.available_stock,
            "reorderPoint": inv.safety_stock,
            "leadTimeDays": inv.lead_time_days,
            "unitCost": 0.0,
            "status": _derive_stock_status(inv.available_stock, inv.safety_stock),
        }
        for inv, prod, wh in rows
    ]


@router.post("/inventory", status_code=201)
def create_inventory_record(
    body: InventoryCreateBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    if body.stock < 0 or body.reorderPoint < 0 or body.leadTimeDays <= 0:
        raise HTTPException(422, "Invalid stock, reorderPoint, or leadTimeDays value")

    prod = db.scalar(select(Product).where(Product.sku == body.sku.strip()))
    if prod is None:
        prod = Product(sku=body.sku.strip(), name=body.name.strip(), category=body.category.strip())
        db.add(prod)
        db.flush()

    wh_code = body.warehouse.strip()[:50]
    wh = db.scalar(select(Warehouse).where(Warehouse.code == wh_code))
    if wh is None:
        wh = Warehouse(code=wh_code, name=body.warehouse.strip(), location=body.warehouse.strip())
        db.add(wh)
        db.flush()

    existing = db.scalar(
        select(Inventory).where(
            Inventory.product_id == prod.id, Inventory.warehouse_id == wh.id
        )
    )
    if existing is not None:
        raise HTTPException(409, "Inventory record already exists for this product and warehouse")

    inv = Inventory(
        product_id=prod.id,
        warehouse_id=wh.id,
        available_stock=body.stock,
        safety_stock=body.reorderPoint,
        lead_time_days=body.leadTimeDays,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return {
        "id": str(inv.id),
        "sku": prod.sku,
        "name": prod.name,
        "category": prod.category,
        "warehouse": wh.name,
        "stock": inv.available_stock,
        "reorderPoint": inv.safety_stock,
        "leadTimeDays": inv.lead_time_days,
        "unitCost": 0.0,
        "status": _derive_stock_status(inv.available_stock, inv.safety_stock),
    }


@router.put("/inventory/{inventory_id}")
def update_inventory_record(
    inventory_id: int,
    body: InventoryUpdateBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    inv = db.get(Inventory, inventory_id)
    if inv is None:
        raise HTTPException(404, f"Inventory '{inventory_id}' not found")
    if body.stock is not None:
        if body.stock < 0:
            raise HTTPException(422, "stock must be >= 0")
        inv.available_stock = body.stock
    if body.reorderPoint is not None:
        if body.reorderPoint < 0:
            raise HTTPException(422, "reorderPoint must be >= 0")
        inv.safety_stock = body.reorderPoint
    if body.leadTimeDays is not None:
        if body.leadTimeDays <= 0:
            raise HTTPException(422, "leadTimeDays must be > 0")
        inv.lead_time_days = body.leadTimeDays
    db.commit()
    db.refresh(inv)
    prod = db.get(Product, inv.product_id)
    wh = db.get(Warehouse, inv.warehouse_id)
    return {
        "id": str(inv.id),
        "sku": prod.sku if prod else "",
        "name": prod.name if prod else "",
        "category": prod.category if prod else "",
        "warehouse": wh.name if wh else "",
        "stock": inv.available_stock,
        "reorderPoint": inv.safety_stock,
        "leadTimeDays": inv.lead_time_days,
        "unitCost": 0.0,
        "status": _derive_stock_status(inv.available_stock, inv.safety_stock),
    }


@router.get("/suppliers")
def list_suppliers(
    limit: int = 25,
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    """Return scored Olist historical seller records from Member 2's supplier module."""
    try:
        from agentic_ai.adapters.supplier_adapter import get_supplier_adapter

        svc = get_supplier_adapter()._get_service()
        df = (
            svc.df[svc.df["historical_order_volume"] >= 10]
            .sort_values(["historical_order_volume", "supplier_score"], ascending=[False, False])
            .head(min(limit, 100))
        )
        return [
            {
                "id": str(r["seller_id"]),
                "name": f"Olist Seller {str(r['seller_id'])[:8]} ({r.get('seller_city', 'BR')})",
                "region": str(r.get("seller_state", "BR")),
                "category": "Olist Marketplace Seller (Historical)",
                "performanceScore": round(float(r["supplier_score"]), 1),
                "deliveryReliability": round(float(r["on_time_delivery_rate"]) * 100.0, 1),
                "orderFulfillment": round(float(r["order_fulfilment_rate"]) * 100.0, 1),
                "leadTimeDays": round(float(r["average_lead_time_days"]), 1),
                "riskLevel": str(r["risk_category"]).title(),
                "activeContracts": int(r["historical_order_volume"]),
                "isHistoricalMarketplaceSeller": True,
            }
            for _, r in df.iterrows()
        ]
    except Exception as exc:
        raise HTTPException(503, f"Supplier reliability service unavailable: {exc}") from exc


@router.post("/analytics/demand-forecast")
def run_demand_forecast(
    body: dict[str, Any],
    user: User = Depends(current_user),
) -> dict[str, Any]:
    from agentic_ai.adapters.demand_adapter import get_demand_adapter

    try:
        return get_demand_adapter().forecast(
            product_id=str(body["product_id"]),
            store_id=str(body["store_id"]),
            horizon_days=int(body.get("horizon_days", 7)),
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(503, f"Demand forecasting artifact unavailable: {exc}") from exc


@router.post("/analytics/shipment-delay")
def run_shipment_delay(
    body: dict[str, Any],
    user: User = Depends(current_user),
) -> dict[str, Any]:
    from agentic_ai.adapters.shipment_adapter import get_shipment_adapter

    try:
        return get_shipment_adapter().predict_delay(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(503, f"Shipment delay model artifact unavailable: {exc}") from exc


@router.post("/analytics/route-optimisation")
def run_route_optimisation(
    body: dict[str, Any] | None = None,
    user: User = Depends(current_user),
) -> dict[str, Any]:
    from agentic_ai.adapters.routing_adapter import get_routing_adapter

    b = body or {}
    return get_routing_adapter().optimise_routes(
        n_customers=int(b.get("n_customers", 15)),
        enforce_time_windows=bool(b.get("enforce_time_windows", True)),
    )


@router.post("/analytics/anomaly-check")
def run_anomaly_check(
    body: dict[str, Any],
    user: User = Depends(current_user),
) -> dict[str, Any]:
    from agentic_ai.adapters.anomaly_adapter import get_anomaly_adapter

    entity_id = str(body.get("entity_id") or "ENT-1")
    features = body.get("features") or {}
    return get_anomaly_adapter().score_shipment_order(entity_id, features)
