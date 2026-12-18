"""Calamity, Disruption Management, Impact Analysis & Recovery Orchestration FastAPI endpoints."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import current_user, require_permission, writer
from app.db.database import get_db
from app.models.disruptions import (
    DisruptionAuditLog,
    DisruptionEvent,
    RecoveryExecutionRecord,
    RecoveryPlanOption,
)
from app.models.shipment import Shipment
from app.models.user import User
from app.services.disruptions import (
    DRIVER_INCIDENT_CATEGORIES,
    analyze_disruption_impact_db,
    approve_recovery_plan,
    ensure_disruption_access,
    execute_recovery_plan,
    generate_recovery_plans,
    reject_recovery_plan,
    report_disruption,
    resolve_evidence_path,
    save_incident_evidence,
    submit_driver_incident,
    transition_disruption_lifecycle,
    verify_disruption,
)

router = APIRouter(prefix="/api", tags=["Disruption & Recovery Orchestration"])


class ReportDisruptionBody(BaseModel):
    disruption_type: str
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    severity_level: str = "MEDIUM"
    source: str = "operator_report"
    affected_location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    shipment_id: int | None = None
    order_id: int | None = None
    warehouse_id: int | None = None
    distributor_id: int | None = None
    reported_affected_qty: int = Field(default=0, ge=0)
    evidence_reference: str | None = None
    confidence_level: float | None = Field(default=None, ge=0.0, le=1.0)
    is_synthetic: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)
    estimated_end_at: datetime | None = None


class DriverIncidentReportBody(BaseModel):
    shipment_id: int
    category: str = Field(min_length=2, max_length=40)
    severity_level: str = Field(default="MEDIUM", min_length=3, max_length=20)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=2000)
    affected_location: str | None = Field(default=None, max_length=200)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    location_status: str = Field(default="MANUAL", max_length=32)
    occurred_at: datetime | None = None
    cargo_affected: bool = False
    can_continue: bool = True
    reported_affected_qty: int = Field(default=0, ge=0)
    is_synthetic: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class IncidentStatusUpdateBody(BaseModel):
    status: str = Field(min_length=2, max_length=30)
    notes: str | None = Field(default=None, max_length=1000)


class VerifyDisruptionBody(BaseModel):
    confirmed_damage_qty: int = Field(default=0, ge=0)
    confirmed_missing_qty: int = Field(default=0, ge=0)
    evidence_reference: str | None = None
    severity_level: str | None = None


class LifecycleBody(BaseModel):
    target_status: str
    resolution_notes: str | None = None


class GenerateRecoveryBody(BaseModel):
    product_id: int | None = None
    required_qty: int | None = Field(default=None, gt=0)


class ExecuteRecoveryBody(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=128)


class DecisionReasonBody(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


def _serialize_incident(d: DisruptionEvent) -> dict[str, Any]:
    return {
        "id": d.id,
        "disruption_code": d.disruption_code,
        "title": d.title,
        "description": d.description,
        "source": d.source,
        "disruption_type": d.disruption_type,
        "verification_status": d.verification_status,
        "lifecycle_status": d.lifecycle_status,
        "severity_level": d.severity_level,
        "affected_location": d.affected_location,
        "latitude": d.latitude,
        "longitude": d.longitude,
        "shipment_id": d.shipment_id,
        "order_id": d.order_id,
        "warehouse_id": d.warehouse_id,
        "distributor_id": d.distributor_id,
        "reported_affected_qty": d.reported_affected_qty,
        "confirmed_damage_qty": d.confirmed_damage_qty,
        "confirmed_missing_qty": d.confirmed_missing_qty,
        "evidence_reference": d.evidence_reference,
        "evidence_filename": d.evidence_filename,
        "evidence_mime_type": d.evidence_mime_type,
        "evidence_size_bytes": d.evidence_size_bytes,
        "cargo_affected": d.cargo_affected,
        "can_continue": d.can_continue,
        "location_status": d.location_status,
        "reported_by": d.reported_by,
        "acknowledged_by": d.acknowledged_by,
        "acknowledged_at": d.acknowledged_at.isoformat() if d.acknowledged_at else None,
        "confidence_level": d.confidence_level,
        "recovery_status": d.recovery_status,
        "is_synthetic": d.is_synthetic,
        "resolution_notes": d.resolution_notes,
        "occurred_at": d.occurred_at.isoformat(),
        "verified_at": d.verified_at.isoformat() if d.verified_at else None,
        "created_at": d.created_at.isoformat(),
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


def _enrich_incident(db: Session, d: DisruptionEvent, *, include_audit: bool = False) -> dict[str, Any]:
    out = _serialize_incident(d)
    sh = db.get(Shipment, d.shipment_id) if d.shipment_id else None
    rep = db.get(User, d.reported_by) if d.reported_by else None
    out["shipment_tracking_id"] = sh.tracking_id if sh else None
    out["shipment_status"] = sh.status if sh else None
    out["reporting_driver"] = rep.username if rep else None
    if include_audit:
        logs = db.scalars(
            select(DisruptionAuditLog)
            .where(DisruptionAuditLog.disruption_id == d.id)
            .order_by(DisruptionAuditLog.id.asc())
        ).all()
        out["audit_history"] = [
            {
                "id": log.id,
                "previous_status": log.previous_status,
                "new_status": log.new_status,
                "acting_user_id": log.acting_user_id,
                "notes": log.notes,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ]
    return out


def _serialize_plan(p: RecoveryPlanOption) -> dict[str, Any]:
    return {
        "id": p.id,
        "plan_code": p.plan_code,
        "disruption_id": p.disruption_id,
        "strategy_type": p.strategy_type,
        "title": p.title,
        "source_distributor_id": p.source_distributor_id,
        "source_warehouse_id": p.source_warehouse_id,
        "product_id": p.product_id,
        "replacement_qty": p.replacement_qty,
        "remaining_shortage_qty": p.remaining_shortage_qty,
        "estimated_recovery_hours": p.estimated_recovery_hours,
        "estimated_cost": str(p.estimated_cost) if p.estimated_cost is not None else None,
        "reliability_score": p.reliability_score,
        "recovery_score": p.recovery_score,
        "scoring_weights": json.loads(p.scoring_weights_json or "{}"),
        "limitations": json.loads(p.limitations_json or "[]"),
        "allocations": json.loads(p.allocations_json) if p.allocations_json else [],
        "explanation": json.loads(p.explanation_json) if p.explanation_json else None,
        "decision_reason": p.decision_reason,
        "rationale": p.rationale,
        "approval_status": p.approval_status,
        "approved_by": p.approved_by,
        "approved_at": p.approved_at.isoformat() if p.approved_at else None,
        "created_at": p.created_at.isoformat(),
    }


def _serialize_exec(e: RecoveryExecutionRecord) -> dict[str, Any]:
    return {
        "id": e.id,
        "execution_code": e.execution_code,
        "disruption_id": e.disruption_id,
        "plan_option_id": e.plan_option_id,
        "status": e.status,
        "recovered_qty": e.recovered_qty,
        "remaining_shortage_qty": e.remaining_shortage_qty,
        "sourcing_request_id": e.sourcing_request_id,
        "notes": e.notes,
        "started_at": e.started_at.isoformat(),
        "completed_at": e.completed_at.isoformat() if e.completed_at else None,
    }


@router.post("/disruptions/report", status_code=201)
def driver_report_disruption(
    body: DriverIncidentReportBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("shipment.report_disruption")),
) -> dict[str, Any]:
    ev = submit_driver_incident(db, actor=user, **body.model_dump())
    return _enrich_incident(db, ev, include_audit=True)


@router.get("/disruptions/my-reports")
def list_my_driver_reports(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    if user.role != "driver":
        raise HTTPException(403, "Only driver accounts may list driver-submitted reports")
    rows = db.scalars(
        select(DisruptionEvent)
        .where(DisruptionEvent.reported_by == user.id)
        .order_by(DisruptionEvent.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_enrich_incident(db, r) for r in rows]


@router.get("/disruptions/{incident_id:int}")
def get_disruption_detail(
    incident_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    ev = db.get(DisruptionEvent, incident_id)
    if ev is None:
        raise HTTPException(404, "Disruption event not found")
    ensure_disruption_access(db, ev, user)
    return _enrich_incident(db, ev, include_audit=True)


@router.patch("/disruptions/{incident_id:int}/status")
def update_disruption_status_endpoint(
    incident_id: int,
    body: IncidentStatusUpdateBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    ev = transition_disruption_lifecycle(
        db,
        disruption_id=incident_id,
        target_status=body.status,
        actor=user,
        resolution_notes=body.notes,
    )
    return _enrich_incident(db, ev, include_audit=True)


@router.post("/disruptions/{incident_id:int}/evidence")
async def upload_disruption_evidence(
    incident_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    content = await file.read()
    ev = save_incident_evidence(
        db,
        disruption_id=incident_id,
        actor=user,
        filename=file.filename or "evidence",
        content_type=file.content_type or "",
        content=content,
    )
    return _enrich_incident(db, ev, include_audit=True)


@router.get("/disruptions/{incident_id:int}/evidence")
def download_disruption_evidence(
    incident_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    ev, path = resolve_evidence_path(db, disruption_id=incident_id, actor=user)
    return FileResponse(
        path=path,
        media_type=ev.evidence_mime_type or "application/octet-stream",
        filename=ev.evidence_filename or path.name,
    )


@router.get("/disruptions/incidents/overview")
def disruption_incidents_overview(
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    all_events = list(db.scalars(select(DisruptionEvent)).all())
    active = [
        e for e in all_events if e.lifecycle_status not in {"RESOLVED", "CLOSED", "REJECTED"}
    ]
    critical = [e for e in active if e.severity_level == "CRITICAL"]
    pending_approvals = len(
        db.scalars(
            select(RecoveryPlanOption).where(RecoveryPlanOption.approval_status == "PENDING")
        ).all()
    )
    in_progress = [e for e in active if e.lifecycle_status == "RECOVERY_IN_PROGRESS"]
    resolved = [e for e in all_events if e.lifecycle_status in {"RESOLVED", "CLOSED"}]
    return {
        "total_active": len(active),
        "critical_count": len(critical),
        "pending_approvals": pending_approvals,
        "recovery_in_progress": len(in_progress),
        "resolved_count": len(resolved),
        "affected_shipment_ids": sorted({e.shipment_id for e in active if e.shipment_id}),
        "affected_order_ids": sorted({e.order_id for e in active if e.order_id}),
    }


@router.post("/disruptions/incidents", status_code=201)
def create_disruption_incident(
    body: ReportDisruptionBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    ev = report_disruption(db, actor=user, **body.model_dump())
    return _serialize_incident(ev)


@router.get("/disruptions/incidents")
def list_disruption_incidents(
    severity: str | None = None,
    category: str | None = None,
    status: str | None = None,
    lifecycle_status: str | None = None,
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(DisruptionEvent)
    if user.role == "operator":
        if user.assigned_warehouse_id is None:
            return []
        query = query.where(DisruptionEvent.warehouse_id == user.assigned_warehouse_id)
    if severity:
        query = query.where(DisruptionEvent.severity_level == severity.strip().upper())
    if category:
        mapped_cat = DRIVER_INCIDENT_CATEGORIES.get(category.strip().upper(), category)
        query = query.where(DisruptionEvent.disruption_type == mapped_cat)
    eff_status = status or lifecycle_status
    if eff_status:
        query = query.where(DisruptionEvent.lifecycle_status == eff_status.strip().upper())
    if date_from is not None:
        query = query.where(DisruptionEvent.occurred_at >= date_from)
    if date_to is not None:
        query = query.where(DisruptionEvent.occurred_at <= date_to)
    if search and search.strip():
        q = f"%{search.strip()}%"
        matching_ship_ids = list(
            db.scalars(select(Shipment.id).where(Shipment.tracking_id.ilike(q))).all()
        )
        filters = [
            DisruptionEvent.title.ilike(q),
            DisruptionEvent.disruption_code.ilike(q),
            DisruptionEvent.affected_location.ilike(q),
        ]
        if matching_ship_ids:
            filters.append(DisruptionEvent.shipment_id.in_(matching_ship_ids))
        query = query.where(or_(*filters))
    rows = db.scalars(
        query.order_by(DisruptionEvent.id.desc()).offset(offset).limit(limit)
    ).all()
    return [_enrich_incident(db, r) for r in rows]


@router.get("/disruptions/incidents/{disruption_id}")
def get_disruption_incident(
    disruption_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    ev = db.get(DisruptionEvent, disruption_id)
    if ev is None:
        raise HTTPException(404, "Disruption event not found")
    return _serialize_incident(ev)


@router.post("/disruptions/incidents/{disruption_id}/verify")
def verify_disruption_incident(
    disruption_id: int,
    body: VerifyDisruptionBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    ev = verify_disruption(db, disruption_id=disruption_id, actor=user, **body.model_dump())
    return _serialize_incident(ev)


@router.patch("/disruptions/incidents/{disruption_id}/lifecycle")
def update_disruption_lifecycle_endpoint(
    disruption_id: int,
    body: LifecycleBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    ev = transition_disruption_lifecycle(
        db,
        disruption_id=disruption_id,
        target_status=body.target_status,
        actor=user,
        resolution_notes=body.resolution_notes,
    )
    return _serialize_incident(ev)


@router.post("/disruptions/incidents/{disruption_id}/impact")
@router.get("/disruptions/incidents/{disruption_id}/impact")
def analyze_disruption_impact_endpoint(
    disruption_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    ev = db.get(DisruptionEvent, disruption_id)
    if ev is not None and user.role == "operator":
        ensure_disruption_access(db, ev, user)
    return analyze_disruption_impact_db(db, disruption_id=disruption_id)


@router.post("/disruptions/incidents/{disruption_id}/recovery-plans", status_code=201)
def generate_recovery_plans_endpoint(
    disruption_id: int,
    body: GenerateRecoveryBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    plans = generate_recovery_plans(
        db,
        disruption_id=disruption_id,
        product_id=body.product_id if body else None,
        required_qty=body.required_qty if body else None,
        actor=user,
    )
    return [_serialize_plan(p) for p in plans]


@router.get("/disruptions/incidents/{disruption_id}/recovery-plans")
def list_recovery_plans_endpoint(
    disruption_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    ev = db.get(DisruptionEvent, disruption_id)
    if ev is not None and user.role == "operator":
        ensure_disruption_access(db, ev, user)
    plans = db.scalars(
        select(RecoveryPlanOption)
        .where(RecoveryPlanOption.disruption_id == disruption_id)
        .order_by(RecoveryPlanOption.recovery_score.desc())
    ).all()
    return [_serialize_plan(p) for p in plans]


@router.post("/recovery/plans/{plan_id}/approve")
def approve_recovery_plan_endpoint(
    plan_id: int,
    body: DecisionReasonBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    plan = approve_recovery_plan(
        db, plan_id=plan_id, actor=user, reason=body.reason if body else None
    )
    return _serialize_plan(plan)


@router.post("/recovery/plans/{plan_id}/reject")
def reject_recovery_plan_endpoint(
    plan_id: int,
    body: DecisionReasonBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    plan = reject_recovery_plan(
        db, plan_id=plan_id, actor=user, reason=body.reason if body else None
    )
    return _serialize_plan(plan)


@router.post("/recovery/plans/{plan_id}/execute")
def execute_recovery_plan_endpoint(
    plan_id: int,
    body: ExecuteRecoveryBody,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> dict[str, Any]:
    exec_rec = execute_recovery_plan(
        db, plan_id=plan_id, actor=user, idempotency_key=body.idempotency_key
    )
    return _serialize_exec(exec_rec)


@router.get("/recovery/executions")
def list_recovery_executions(
    disruption_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
) -> list[dict[str, Any]]:
    query = select(RecoveryExecutionRecord)
    if disruption_id is not None:
        query = query.where(RecoveryExecutionRecord.disruption_id == disruption_id)
    rows = db.scalars(query.order_by(RecoveryExecutionRecord.id.desc())).all()
    return [_serialize_exec(r) for r in rows]
