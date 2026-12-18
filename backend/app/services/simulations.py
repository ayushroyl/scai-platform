"""Isolated What-If Disaster & Supply Chain Simulator (strictly read-only on operational tables)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.distributors import DistributorProductInventory, PartnerDistributor
from app.models.inventory import Inventory
from app.models.ml_lifecycle import ModelRegistry
from app.models.orders import CustomerOrder, CustomerOrderItem
from app.models.product import Product
from app.models.shipment import Shipment
from app.models.simulations import SimulationRun
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.distributors import discover_backup_distributors
from app.services.orders import compute_available_stock

ENGINE_VERSION = "scai-sim-v1.0"
VALID_SCENARIOS = {
    "TRANSPORTATION_CALAMITY",
    "DISTRIBUTOR_FAILURE",
    "DEMAND_SPIKE",
    "WAREHOUSE_LOSS",
    "SUPPLIER_DELAY",
    "COMBINED",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _active_model_versions(db: Session) -> dict[str, str]:
    rows = db.scalars(select(ModelRegistry)).all()
    return {r.model_name: r.deployed_version or "baseline" for r in rows}


def _check_simulation_scope(user: User, warehouse_id: int | None) -> int | None:
    if user.role == "admin":
        return warehouse_id
    if user.role in {"operator", "viewer"}:
        if user.assigned_warehouse_id is None:
            raise HTTPException(
                403,
                "Fail-closed: operator/viewer must be assigned a warehouse to access simulations.",
            )
        if warehouse_id is not None and warehouse_id != user.assigned_warehouse_id:
            raise HTTPException(403, "Cannot run/view simulation outside assigned warehouse scope")
        return user.assigned_warehouse_id
    raise HTTPException(403, "Not authorised to access What-if Simulator")


def run_simulation(
    db: Session,
    *,
    actor: User,
    scenario_type: str,
    title: str,
    params: dict[str, Any],
    warehouse_id: int | None = None,
) -> SimulationRun:
    """Execute a read-only What-if simulation on a live snapshot and persist ONLY to simulation_runs."""
    if actor.role not in {"admin", "operator"}:
        raise HTTPException(403, "Only authorised operators and admins can execute simulations")

    stype = scenario_type.strip().upper()
    if stype not in VALID_SCENARIOS:
        raise HTTPException(400, f"Unsupported scenario_type: {scenario_type}")

    eff_wh_id = _check_simulation_scope(actor, warehouse_id or params.get("warehouse_id"))
    snap_ts = utcnow()
    model_versions = _active_model_versions(db)
    assumptions: list[str] = [
        "Simulation operates strictly on a read-only snapshot; zero operational inventory, orders, or shipments are modified.",
    ]
    warnings: list[str] = []
    baseline_refs: dict[str, Any] = {"warehouse_id": eff_wh_id}
    results: dict[str, Any] = {}

    if stype == "TRANSPORTATION_CALAMITY":
        results = _sim_transport_calamity(db, params, eff_wh_id, baseline_refs, assumptions, warnings)
    elif stype == "DISTRIBUTOR_FAILURE":
        results = _sim_distributor_failure(db, params, eff_wh_id, baseline_refs, assumptions, warnings)
    elif stype == "DEMAND_SPIKE":
        results = _sim_demand_spike(db, params, eff_wh_id, baseline_refs, assumptions, warnings)
    elif stype == "WAREHOUSE_LOSS":
        results = _sim_warehouse_loss(db, params, eff_wh_id, baseline_refs, assumptions, warnings)
    elif stype == "SUPPLIER_DELAY":
        results = _sim_supplier_delay(db, params, eff_wh_id, baseline_refs, assumptions, warnings)
    elif stype == "COMBINED":
        sub_scenarios = params.get("scenarios") or []
        if not isinstance(sub_scenarios, list) or len(sub_scenarios) < 2:
            raise HTTPException(422, "COMBINED scenario requires at least 2 sub-scenarios in params.scenarios")
        seen_types: set[str] = set()
        combined_results: list[dict[str, Any]] = []
        total_shortage = 0
        max_delay = 0.0
        for sub in sub_scenarios:
            sub_t = str(sub.get("scenario_type") or "").upper()
            if sub_t not in VALID_SCENARIOS - {"COMBINED"}:
                raise HTTPException(422, f"Invalid sub-scenario type: {sub_t}")
            if sub_t in seen_types:
                raise HTTPException(422, f"Duplicate/contradictory sub-scenario type in COMBINED: {sub_t}")
            seen_types.add(sub_t)
            sub_p = sub.get("params") or {}
            if sub_t == "TRANSPORTATION_CALAMITY":
                r = _sim_transport_calamity(db, sub_p, eff_wh_id, baseline_refs, assumptions, warnings)
            elif sub_t == "DISTRIBUTOR_FAILURE":
                r = _sim_distributor_failure(db, sub_p, eff_wh_id, baseline_refs, assumptions, warnings)
            elif sub_t == "DEMAND_SPIKE":
                r = _sim_demand_spike(db, sub_p, eff_wh_id, baseline_refs, assumptions, warnings)
            elif sub_t == "WAREHOUSE_LOSS":
                r = _sim_warehouse_loss(db, sub_p, eff_wh_id, baseline_refs, assumptions, warnings)
            else:
                r = _sim_supplier_delay(db, sub_p, eff_wh_id, baseline_refs, assumptions, warnings)
            total_shortage += int(r.get("remaining_shortage") or r.get("estimated_shortage") or 0)
            max_delay = max(max_delay, float(r.get("estimated_delay_hours") or 0.0))
            combined_results.append({"scenario_type": sub_t, "result": r})
        results = {
            "sub_results": combined_results,
            "estimated_shortage": total_shortage,
            "estimated_delay_hours": max_delay,
            "recovery_feasibility": "PARTIAL" if total_shortage > 0 else "FEASIBLE",
            "risk_level": "CRITICAL" if total_shortage > 0 or max_delay >= 48 else "HIGH",
        }

    sim = SimulationRun(
        simulation_code=f"SIM-{uuid4().hex[:10].upper()}",
        scenario_type=stype,
        title=title.strip(),
        warehouse_id=eff_wh_id,
        input_params_json=json.dumps(params),
        snapshot_timestamp=snap_ts,
        baseline_refs_json=json.dumps(baseline_refs),
        model_versions_json=json.dumps(model_versions),
        engine_version=ENGINE_VERSION,
        results_json=json.dumps(results),
        assumptions_json=json.dumps(assumptions),
        warnings_json=json.dumps(warnings),
        status="COMPLETED",
        is_simulated=True,
        created_by=actor.id,
    )
    db.add(sim)
    db.commit()
    db.refresh(sim)
    return sim


def _sim_transport_calamity(
    db: Session,
    params: dict[str, Any],
    wh_id: int | None,
    baseline_refs: dict[str, Any],
    assumptions: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    shipment_id = params.get("shipment_id")
    delay_hours = float(params.get("delay_hours", 24))
    affected_pct = float(params.get("affected_pct", 100))
    if delay_hours < 0 or not (0 <= affected_pct <= 100):
        raise HTTPException(422, "delay_hours must be >= 0 and affected_pct must be between 0 and 100")

    sh = db.get(Shipment, int(shipment_id)) if shipment_id is not None else None
    if shipment_id is not None and sh is None:
        raise HTTPException(404, f"Shipment {shipment_id} not found")
    if sh is not None and wh_id is not None and sh.origin_warehouse_id != wh_id:
        raise HTTPException(403, "Shipment is outside your assigned warehouse scope")

    affected_qty = int(round((sh.quantity if sh else int(params.get("affected_qty", 50))) * (affected_pct / 100.0)))
    affected_orders = [sh.order_id] if (sh and sh.order_id) else []
    product_id = params.get("product_id")
    alt_plan: list[dict[str, Any]] = []
    fulfilled = 0
    if product_id is not None and affected_qty > 0:
        disc = discover_backup_distributors(
            db,
            product_id=int(product_id),
            required_qty=affected_qty,
            target_lat=sh.destination_lat if sh else None,
            target_lng=sh.destination_lng if sh else None,
        )
        alt_plan = disc["recommended_plan"]
        fulfilled = disc["total_fulfillable_qty"]
    else:
        warnings.append("No product_id provided; backup distributor alternatives were not evaluated.")

    shortage = max(0, affected_qty - fulfilled)
    baseline_refs["shipment_id"] = sh.id if sh else None
    assumptions.append(f"Simulated {params.get('incident_type', 'Route Calamity')} delaying transit by {delay_hours}h on {affected_pct}% of cargo.")
    return {
        "affected_shipments": [sh.tracking_id] if sh else [],
        "affected_orders": affected_orders,
        "estimated_delay_hours": delay_hours,
        "affected_qty": affected_qty,
        "quantity_fulfilled": fulfilled,
        "remaining_shortage": shortage,
        "alternative_distributors": alt_plan,
        "recovery_feasibility": "FEASIBLE" if shortage == 0 and alt_plan else ("PARTIAL" if fulfilled > 0 else "UNRESOLVED"),
        "risk_level": "CRITICAL" if shortage > 0 or delay_hours >= 48 else "HIGH",
    }


def _sim_distributor_failure(
    db: Session,
    params: dict[str, Any],
    wh_id: int | None,
    baseline_refs: dict[str, Any],
    assumptions: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    dist_id = params.get("distributor_id")
    product_id = params.get("product_id")
    required_qty = int(params.get("required_qty", 50))
    if required_qty <= 0:
        raise HTTPException(422, "required_qty must be positive")
    if dist_id is not None and db.get(PartnerDistributor, int(dist_id)) is None:
        raise HTTPException(404, f"Distributor {dist_id} not found")

    baseline_refs["excluded_distributor_id"] = dist_id
    fulfilled = 0
    alternatives: list[dict[str, Any]] = []
    if product_id is not None:
        disc = discover_backup_distributors(db, product_id=int(product_id), required_qty=required_qty)
        for cand in disc["candidates"]:
            if dist_id is not None and cand["distributor_id"] == int(dist_id):
                continue
            take = min(required_qty - fulfilled, cand["available_stock"])
            if take > 0:
                alternatives.append({**cand, "simulated_alloc_qty": take})
                fulfilled += take
    else:
        warnings.append("No product_id provided; alternative distributor capacity could not be evaluated.")

    shortage = max(0, required_qty - fulfilled)
    assumptions.append(f"Excluded distributor #{dist_id} from backup sourcing pool.")
    return {
        "affected_shipments": [],
        "affected_orders": [],
        "estimated_delay_hours": float(max((a["lead_time_days"] for a in alternatives), default=3) * 24),
        "quantity_fulfilled": fulfilled,
        "remaining_shortage": shortage,
        "alternative_distributors": alternatives,
        "recovery_feasibility": "FEASIBLE" if shortage == 0 else ("PARTIAL" if fulfilled > 0 else "INSUFFICIENT_STOCK"),
        "risk_level": "HIGH" if shortage > 0 else "MEDIUM",
    }


def _sim_demand_spike(
    db: Session,
    params: dict[str, Any],
    wh_id: int | None,
    baseline_refs: dict[str, Any],
    assumptions: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    product_id = params.get("product_id")
    spike_pct = float(params.get("demand_increase_pct", 30.0))
    horizon_days = int(params.get("horizon_days", 14))
    if spike_pct < 0 or horizon_days <= 0:
        raise HTTPException(422, "demand_increase_pct must be >= 0 and horizon_days > 0")

    base_daily = float(params.get("baseline_daily_demand", 10.0))
    revised_demand = int(round(base_daily * (1.0 + spike_pct / 100.0) * horizon_days))
    avail = 0
    if product_id is not None:
        q = select(Inventory).where(Inventory.product_id == int(product_id))
        if wh_id is not None:
            q = q.where(Inventory.warehouse_id == wh_id)
        invs = list(db.scalars(q).all())
        avail = sum(compute_available_stock(i) for i in invs)
    else:
        warnings.append("No product_id provided; simulated against 0 physical baseline stock.")

    shortfall = max(0, revised_demand - avail)
    assumptions.append(f"Applied +{spike_pct}% demand spike over {horizon_days} days (baseline daily={base_daily}).")
    return {
        "affected_shipments": [],
        "affected_orders": [],
        "revised_demand_qty": revised_demand,
        "baseline_available_stock": avail,
        "quantity_fulfilled": min(avail, revised_demand),
        "remaining_shortage": shortfall,
        "estimated_delay_hours": 48.0 if shortfall > 0 else 0.0,
        "recovery_feasibility": "FEASIBLE" if shortfall == 0 else "REPLENISHMENT_REQUIRED",
        "risk_level": "HIGH" if shortfall > 0 else "LOW",
    }


def _sim_warehouse_loss(
    db: Session,
    params: dict[str, Any],
    wh_id: int | None,
    baseline_refs: dict[str, Any],
    assumptions: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    target_wh = wh_id or params.get("warehouse_id")
    product_id = params.get("product_id")
    lost_qty = int(params.get("lost_qty", 40))
    if lost_qty < 0:
        raise HTTPException(422, "lost_qty cannot be negative")

    q = select(Inventory)
    if target_wh is not None:
        q = q.where(Inventory.warehouse_id == int(target_wh))
    if product_id is not None:
        q = q.where(Inventory.product_id == int(product_id))
    invs = list(db.scalars(q).all())
    current_avail = sum(compute_available_stock(i) for i in invs)
    revised_stock = max(0, current_avail - lost_qty)
    exposure = max(0, lost_qty - current_avail) if lost_qty > current_avail else lost_qty

    assumptions.append(f"Simulated loss of {lost_qty} units against baseline available stock {current_avail}.")
    if not invs:
        warnings.append("No matching operational inventory rows found for specified warehouse/product.")
    return {
        "affected_shipments": [],
        "affected_orders": [],
        "baseline_available_stock": current_avail,
        "simulated_remaining_stock": revised_stock,
        "quantity_fulfilled": revised_stock,
        "remaining_shortage": exposure if revised_stock == 0 else 0,
        "estimated_delay_hours": 24.0 if revised_stock == 0 else 0.0,
        "recovery_feasibility": "TRANSFER_OR_BACKUP_NEEDED" if revised_stock == 0 else "ABSORBED_BY_BUFFER",
        "risk_level": "CRITICAL" if revised_stock == 0 else "MEDIUM",
    }


def _sim_supplier_delay(
    db: Session,
    params: dict[str, Any],
    wh_id: int | None,
    baseline_refs: dict[str, Any],
    assumptions: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    add_days = int(params.get("additional_lead_time_days", 4))
    if add_days < 0:
        raise HTTPException(422, "additional_lead_time_days cannot be negative")
    assumptions.append(f"Simulated +{add_days} days supplier lead-time increase.")
    return {
        "affected_shipments": [],
        "affected_orders": [],
        "additional_lead_time_days": add_days,
        "estimated_delay_hours": float(add_days * 24),
        "quantity_fulfilled": 0,
        "remaining_shortage": 0,
        "recovery_feasibility": "BACKUP_DISTRIBUTOR_RECOMMENDED" if add_days >= 3 else "MONITOR",
        "risk_level": "HIGH" if add_days >= 3 else "MEDIUM",
    }


def serialize_simulation(s: SimulationRun) -> dict[str, Any]:
    return {
        "id": s.id,
        "simulation_code": s.simulation_code,
        "scenario_type": s.scenario_type,
        "title": s.title,
        "warehouse_id": s.warehouse_id,
        "input_params": json.loads(s.input_params_json or "{}"),
        "snapshot_timestamp": s.snapshot_timestamp.isoformat(),
        "baseline_refs": json.loads(s.baseline_refs_json or "{}"),
        "model_versions": json.loads(s.model_versions_json or "{}"),
        "engine_version": s.engine_version,
        "results": json.loads(s.results_json or "{}"),
        "assumptions": json.loads(s.assumptions_json or "[]"),
        "warnings": json.loads(s.warnings_json or "[]"),
        "status": s.status,
        "is_simulated": s.is_simulated,
        "created_by": s.created_by,
        "created_at": s.created_at.isoformat(),
    }


def compare_simulations(
    db: Session, *, simulation_ids: list[int], user: User
) -> list[dict[str, Any]]:
    _check_simulation_scope(user, None)
    rows = list(
        db.scalars(
            select(SimulationRun).where(SimulationRun.id.in_(simulation_ids))
        ).all()
    )
    if user.role in {"operator", "viewer"} and user.assigned_warehouse_id is not None:
        rows = [
            r
            for r in rows
            if r.warehouse_id is None or r.warehouse_id == user.assigned_warehouse_id
        ]
    return [serialize_simulation(r) for r in rows]
