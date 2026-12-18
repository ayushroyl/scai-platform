"""Predictive Risk Intelligence & Isolated What-if Simulator FastAPI endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import current_user, writer
from app.db.database import get_db
from app.models.simulations import SimulationRun
from app.models.user import User
from app.services.risk_intelligence import (
    assess_distributor_risks,
    assess_inventory_risks,
    assess_shipment_risks,
    assess_warehouse_and_overview,
)
from app.services.simulations import (
    _check_simulation_scope,
    compare_simulations,
    run_simulation,
    serialize_simulation,
)

router = APIRouter(prefix="/api", tags=["Predictive Risk & What-If Simulator"])


class SimulationCreateBody(BaseModel):
    scenario_type: str = Field(min_length=3, max_length=40)
    title: str = Field(min_length=3, max_length=200)
    warehouse_id: int | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class SimulationCompareBody(BaseModel):
    simulation_ids: list[int] = Field(min_length=2, max_length=10)


@router.get("/risk/overview")
def risk_overview(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    return assess_warehouse_and_overview(db, user)


@router.get("/risk/shipments")
def risk_shipments(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    return assess_shipment_risks(db, user)


@router.get("/risk/inventory")
def risk_inventory(
    horizon_days: int = Query(default=14, ge=1, le=90),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    return assess_inventory_risks(db, user, horizon_days=horizon_days)


@router.get("/risk/distributors")
def risk_distributors(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    return assess_distributor_risks(db, user)


@router.post("/simulations", status_code=201)
def create_and_run_simulation(
    body: SimulationCreateBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    sim = run_simulation(
        db,
        actor=user,
        scenario_type=body.scenario_type,
        title=body.title,
        params=body.params,
        warehouse_id=body.warehouse_id,
    )
    return serialize_simulation(sim)


@router.get("/simulations")
def list_simulations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    _check_simulation_scope(user, None)
    query = select(SimulationRun)
    if user.role in {"operator", "viewer"} and user.assigned_warehouse_id is not None:
        query = query.where(
            (SimulationRun.warehouse_id == user.assigned_warehouse_id)
            | (SimulationRun.warehouse_id.is_(None))
        )
    rows = db.scalars(
        query.order_by(SimulationRun.id.desc()).offset(offset).limit(limit)
    ).all()
    return [serialize_simulation(r) for r in rows]


@router.get("/simulations/{sim_id:int}")
def get_simulation_detail(
    sim_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    sim = db.get(SimulationRun, sim_id)
    if sim is None:
        raise HTTPException(404, "Simulation run not found")
    _check_simulation_scope(user, sim.warehouse_id)
    return serialize_simulation(sim)


@router.post("/simulations/compare")
def compare_simulation_runs(
    body: SimulationCompareBody,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    items = compare_simulations(db, simulation_ids=body.simulation_ids, user=user)
    return {"count": len(items), "simulations": items}
