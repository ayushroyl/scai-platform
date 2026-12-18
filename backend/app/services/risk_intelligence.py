"""Unified Predictive Risk Intelligence service (ML predictions + deterministic risk rules)."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentic_ai.adapters.shipment_adapter import get_shipment_adapter
from app.models.disruptions import DisruptionEvent
from app.models.distributors import (
    BackupSourcingRequest,
    DistributorProductInventory,
    PartnerDistributor,
)
from app.models.inventory import Inventory
from app.models.ml_lifecycle import ModelRegistry
from app.models.orders import CustomerOrder, CustomerOrderItem, PurchaseOrder
from app.models.product import Product
from app.models.shipment import Shipment
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.distributors import (
    compute_distributor_available_stock,
    is_distributor_stock_stale,
)
from app.services.orders import compute_available_stock


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def _get_deployed_model_versions(db: Session) -> dict[str, str]:
    rows = db.scalars(select(ModelRegistry)).all()
    return {
        r.model_name: r.deployed_version or "baseline"
        for r in rows
    }


def _scope_warehouse_id(user: User) -> int | None:
    if user.role == "admin":
        return None
    if user.role in {"operator", "viewer"}:
        if user.assigned_warehouse_id is None:
            raise HTTPException(
                403,
                "Fail-closed: operator/viewer must be assigned a warehouse to view risk assessments.",
            )
        return user.assigned_warehouse_id
    raise HTTPException(403, "Not authorised to access predictive risk intelligence")


def assess_shipment_risks(db: Session, user: User) -> list[dict[str, Any]]:
    """Evaluate active shipments using ShipmentDelayPredictor + pre-delivery operational signals."""
    scoped_wh = _scope_warehouse_id(user)
    now = utcnow()
    query = select(Shipment).where(
        Shipment.status.notin_(("DELIVERED", "CANCELLED"))
    )
    if scoped_wh is not None:
        query = query.where(Shipment.origin_warehouse_id == scoped_wh)

    shipments = list(db.scalars(query.order_by(Shipment.id.desc()).limit(100)).all())
    adapter = get_shipment_adapter()
    assessments: list[dict[str, Any]] = []

    for sh in shipments:
        # Strict leakage guard: only pre-delivery / current fields, never delivered_at
        sched_days = 3
        if sh.expected_delivery is not None and sh.created_at is not None:
            exp = sh.expected_delivery if sh.expected_delivery.tzinfo else sh.expected_delivery.replace(tzinfo=timezone.utc)
            crt = sh.created_at if sh.created_at.tzinfo else sh.created_at.replace(tzinfo=timezone.utc)
            sched_days = max(1, min(30, int((exp - crt).total_seconds() // 86400) or 3))

        has_coords = all(
            v is not None
            for v in (sh.origin_lat, sh.origin_lng, sh.destination_lat, sh.destination_lng)
        )
        route_km = (
            _haversine_km(sh.origin_lat, sh.origin_lng, sh.destination_lat, sh.destination_lng)
            if has_coords
            else sh.route_distance_km
        )

        # Invoke trained ShipmentDelayPredictor
        ml_out: dict[str, Any] | None = None
        ml_error: str | None = None
        try:
            ml_out = adapter.predict_delay(
                {
                    "shipment_id": sh.tracking_id,
                    "scheduled_shipping_days": sched_days,
                    "shipping_mode": "Standard Class",
                    "order_item_quantity": min(50, max(1, sh.quantity)),
                    "product_price": 50.0,
                    "sales": float(min(50, max(1, sh.quantity)) * 50.0),
                    "latitude": float(sh.destination_lat if sh.destination_lat is not None else 12.9716),
                    "longitude": float(sh.destination_lng if sh.destination_lng is not None else 77.5946),
                }
            )
        except Exception as exc:
            ml_error = str(exc)

        active_disruptions = list(
            db.scalars(
                select(DisruptionEvent).where(
                    DisruptionEvent.shipment_id == sh.id,
                    DisruptionEvent.lifecycle_status.notin_(("CLOSED", "REJECTED", "RESOLVED")),
                )
            ).all()
        )

        rule_score = 0.0
        factors: list[str] = []
        if sh.status in {"DELAYED", "MISSING"}:
            rule_score += 40.0
            factors.append(f"Shipment already in status '{sh.status}'")
        if active_disruptions:
            rule_score += 35.0
            factors.append(f"{len(active_disruptions)} active disruption(s) linked")
        if route_km is not None and route_km > 350:
            rule_score += 10.0
            factors.append(f"Long corridor distance ({route_km} km)")
        if sh.expected_delivery is not None:
            exp = sh.expected_delivery if sh.expected_delivery.tzinfo else sh.expected_delivery.replace(tzinfo=timezone.utc)
            hours_left = (exp - now).total_seconds() / 3600.0
            if hours_left < 12:
                rule_score += 20.0
                factors.append("Delivery deadline within 12 hours")

        ml_prob = float(ml_out["delay_probability"]) if ml_out else 0.0
        ml_days = float(ml_out["predicted_delay_days"]) if ml_out else 0.0
        if ml_out:
            factors.extend(ml_out.get("top_risk_factors", [])[:2])

        combined_score = round(min(100.0, (ml_prob * 55.0) + rule_score), 2)
        if combined_score >= 75:
            risk_cat = "CRITICAL"
        elif combined_score >= 50:
            risk_cat = "HIGH"
        elif combined_score >= 25:
            risk_cat = "MEDIUM"
        else:
            risk_cat = "LOW"

        revised_eta = None
        if sh.expected_delivery is not None and ml_days > 0:
            exp = sh.expected_delivery if sh.expected_delivery.tzinfo else sh.expected_delivery.replace(tzinfo=timezone.utc)
            revised_eta = (exp + timedelta(days=ml_days)).isoformat()

        data_completeness = "COMPLETE" if (has_coords and ml_out is not None) else "INCOMPLETE"
        assessments.append(
            {
                "entity_id": sh.tracking_id,
                "entity_type": "SHIPMENT",
                "shipment_id": sh.id,
                "status": sh.status,
                "risk_category": risk_cat,
                "risk_score": combined_score,
                "ml_delay_score": round(ml_prob, 4) if ml_out else None,
                "predicted_delay_days": round(ml_days, 2) if ml_out else None,
                "original_expected_delivery": sh.expected_delivery.isoformat() if sh.expected_delivery else None,
                "estimated_revised_delivery": revised_eta,
                "route_distance_km": route_km,
                "contributing_factors": factors or ["Nominal transit parameters"],
                "evidence_source": "DataCo ShipmentDelayPredictor + Operational Shipment/Disruption DB",
                "model_version": ml_out["model_version"] if ml_out else "unavailable",
                "ml_error": ml_error,
                "assessment_timestamp": now.isoformat(),
                "data_completeness": data_completeness,
                "recommended_action": (
                    "Review route/backup distributor recovery options"
                    if risk_cat in {"HIGH", "CRITICAL"}
                    else "Continue standard transit monitoring"
                ),
            }
        )

    assessments.sort(key=lambda a: -a["risk_score"])
    return assessments


def assess_inventory_risks(db: Session, user: User, horizon_days: int = 14) -> list[dict[str, Any]]:
    """Evaluate stockout & excess risks using available = on_hand - reserved - damaged and incoming POs."""
    scoped_wh = _scope_warehouse_id(user)
    now = utcnow()
    query = select(Inventory, Product, Warehouse).join(
        Product, Inventory.product_id == Product.id
    ).join(Warehouse, Inventory.warehouse_id == Warehouse.id)
    if scoped_wh is not None:
        query = query.where(Inventory.warehouse_id == scoped_wh)

    rows = db.execute(query.order_by(Inventory.id.asc())).all()
    assessments: list[dict[str, Any]] = []

    for inv, prod, wh in rows:
        avail = compute_available_stock(inv)
        incoming_pos = list(
            db.scalars(
                select(PurchaseOrder).where(
                    PurchaseOrder.product_id == prod.id,
                    PurchaseOrder.warehouse_id == wh.id,
                    PurchaseOrder.status.in_(("APPROVED", "ORDERED", "PARTIALLY_RECEIVED")),
                )
            ).all()
        )
        incoming_qty = sum(max(0, po.ordered_qty - po.received_qty) for po in incoming_pos)
        reorder_pt = max(inv.safety_stock, inv.lead_time_days * 5)

        if avail == 0:
            alert = "CRITICAL_SHORTAGE"
            risk_cat = "CRITICAL"
            score = 95.0
        elif avail <= inv.safety_stock:
            alert = "HIGH_STOCKOUT_RISK"
            risk_cat = "HIGH"
            score = 75.0
        elif avail <= reorder_pt:
            alert = "APPROACHING_REORDER_POINT"
            risk_cat = "MEDIUM"
            score = 50.0
        elif avail > max(100, reorder_pt * 4):
            alert = "EXCESS_INVENTORY"
            risk_cat = "LOW"
            score = 20.0
        else:
            alert = "LOW_STOCK" if avail < reorder_pt * 1.25 else "NOMINAL"
            risk_cat = "LOW"
            score = 15.0

        factors = [
            f"Physical available={avail} (on_hand={inv.on_hand_qty}, reserved={inv.reserved_qty}, damaged={inv.damaged_qty})",
            f"Safety stock={inv.safety_stock}, lead_time={inv.lead_time_days}d",
        ]
        if incoming_qty > 0:
            factors.append(f"Unreceived incoming PO qty={incoming_qty} (excluded from physical availability)")

        assessments.append(
            {
                "entity_id": f"{wh.code}:{prod.sku}",
                "entity_type": "INVENTORY",
                "product_id": prod.id,
                "sku": prod.sku,
                "product_name": prod.name,
                "warehouse_id": wh.id,
                "warehouse_code": wh.code,
                "available_stock": avail,
                "incoming_po_qty": incoming_qty,
                "safety_stock": inv.safety_stock,
                "reorder_point": reorder_pt,
                "horizon_days": horizon_days,
                "alert_type": alert,
                "risk_category": risk_cat,
                "risk_score": score,
                "contributing_factors": factors,
                "evidence_source": "Deterministic Operational Inventory + PurchaseOrder DB",
                "model_version": "deterministic-inv-v1",
                "assessment_timestamp": now.isoformat(),
                "data_completeness": "COMPLETE",
                "recommended_action": (
                    "Trigger replenishment review or backup sourcing"
                    if risk_cat in {"HIGH", "CRITICAL"}
                    else "Monitor stock levels"
                ),
            }
        )

    assessments.sort(key=lambda a: -a["risk_score"])
    return assessments


def assess_distributor_risks(db: Session, user: User) -> list[dict[str, Any]]:
    """Evaluate operational PartnerDistributors (never Olist historical sellers)."""
    _scope_warehouse_id(user)
    now = utcnow()
    distributors = list(db.scalars(select(PartnerDistributor).order_by(PartnerDistributor.id.asc())).all())
    assessments: list[dict[str, Any]] = []

    for dist in distributors:
        invs = list(
            db.scalars(
                select(DistributorProductInventory).where(
                    DistributorProductInventory.distributor_id == dist.id
                )
            ).all()
        )
        inv_ids = [i.id for i in invs]
        reqs = (
            list(
                db.scalars(
                    select(BackupSourcingRequest).where(
                        BackupSourcingRequest.distributor_inventory_id.in_(inv_ids)
                    )
                ).all()
            )
            if inv_ids
            else []
        )
        decided_reqs = [r for r in reqs if r.status in {"RESERVED", "DISPATCHED", "COMPLETED", "REJECTED"}]
        rejected = [r for r in decided_reqs if r.status == "REJECTED"]
        stale_count = sum(1 for i in invs if is_distributor_stock_stale(i))
        total_avail = sum(compute_distributor_available_stock(i) for i in invs)

        insufficient_evidence = len(decided_reqs) < 2
        if dist.partnership_status != "ACTIVE":
            risk_cat = "CRITICAL"
            score = 90.0
            data_status = "PARTNERSHIP_INACTIVE"
        elif insufficient_evidence:
            risk_cat = "LOW DATA / INSUFFICIENT EVIDENCE"
            score = 35.0
            data_status = "INSUFFICIENT_HISTORY"
        else:
            rej_rate = len(rejected) / len(decided_reqs)
            score = round(min(100.0, rej_rate * 70.0 + (20.0 if stale_count > 0 else 0.0)), 2)
            risk_cat = "HIGH" if score >= 60 else ("MEDIUM" if score >= 30 else "LOW")
            data_status = "VERIFIED_OPERATIONAL_HISTORY"

        factors = [
            f"Partnership status: {dist.partnership_status}",
            f"Decided sourcing requests: {len(decided_reqs)} (rejected: {len(rejected)})",
            f"Total available backup stock across {len(invs)} SKU(s): {total_avail}",
        ]
        if stale_count > 0:
            factors.append(f"{stale_count} SKU inventory record(s) have stale verification (>72h)")

        assessments.append(
            {
                "entity_id": dist.distributor_code,
                "entity_type": "DISTRIBUTOR",
                "distributor_id": dist.id,
                "name": dist.name,
                "partnership_status": dist.partnership_status,
                "risk_category": risk_cat,
                "risk_score": score,
                "data_status": data_status,
                "is_synthetic": dist.is_synthetic,
                "total_available_stock": total_avail,
                "contributing_factors": factors,
                "evidence_source": "Operational PartnerDistributor & BackupSourcingRequest DB",
                "model_version": "deterministic-dist-v1",
                "assessment_timestamp": now.isoformat(),
                "data_completeness": "INCOMPLETE" if insufficient_evidence else "COMPLETE",
                "recommended_action": (
                    "Collect more fulfilment history or verify stock freshness before relying on partner"
                    if insufficient_evidence or stale_count > 0
                    else "Partner reliability within normal operational bounds"
                ),
            }
        )

    return assessments


def assess_warehouse_and_overview(db: Session, user: User) -> dict[str, Any]:
    scoped_wh = _scope_warehouse_id(user)
    now = utcnow()
    ship_risks = assess_shipment_risks(db, user)
    inv_risks = assess_inventory_risks(db, user)
    dist_risks = assess_distributor_risks(db, user)

    wh_query = select(Warehouse)
    if scoped_wh is not None:
        wh_query = wh_query.where(Warehouse.id == scoped_wh)
    warehouses = list(db.scalars(wh_query.order_by(Warehouse.id.asc())).all())

    wh_risks: list[dict[str, Any]] = []
    for wh in warehouses:
        wh_invs = [i for i in inv_risks if i["warehouse_id"] == wh.id]
        critical_cnt = sum(1 for i in wh_invs if i["risk_category"] in {"HIGH", "CRITICAL"})
        avg_score = round(sum(i["risk_score"] for i in wh_invs) / len(wh_invs), 2) if wh_invs else 0.0
        wh_risks.append(
            {
                "entity_id": wh.code,
                "entity_type": "WAREHOUSE",
                "warehouse_id": wh.id,
                "name": wh.name,
                "risk_category": "HIGH" if critical_cnt > 0 else "LOW",
                "risk_score": avg_score,
                "at_risk_skus": critical_cnt,
                "total_skus": len(wh_invs),
                "contributing_factors": [f"{critical_cnt} of {len(wh_invs)} SKU(s) at high/critical stockout risk"],
                "evidence_source": "Aggregated Warehouse Inventory Risk",
                "model_version": "deterministic-wh-v1",
                "assessment_timestamp": now.isoformat(),
                "data_completeness": "COMPLETE",
                "recommended_action": "Review warehouse replenishment" if critical_cnt > 0 else "Nominal",
            }
        )

    # Orders at risk (open orders linked to high/critical shipments or shortages)
    risky_order_ids = set()
    for s in ship_risks:
        if s["risk_category"] in {"HIGH", "CRITICAL"}:
            sh = db.get(Shipment, s["shipment_id"])
            if sh and sh.order_id:
                risky_order_ids.add(sh.order_id)

    return {
        "assessment_timestamp": now.isoformat(),
        "model_versions": _get_deployed_model_versions(db),
        "summary": {
            "high_risk_shipments": sum(1 for s in ship_risks if s["risk_category"] in {"HIGH", "CRITICAL"}),
            "stockout_warnings": sum(1 for i in inv_risks if i["risk_category"] in {"HIGH", "CRITICAL"}),
            "orders_at_risk": len(risky_order_ids),
            "distributors_low_data": sum(1 for d in dist_risks if "LOW DATA" in d["risk_category"]),
        },
        "shipments": ship_risks,
        "inventory": inv_risks,
        "distributors": dist_risks,
        "warehouses": wh_risks,
    }
