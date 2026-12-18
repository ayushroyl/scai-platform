"""ML Model Lifecycle, Registry, Training, Drift Monitoring, Approval, Promotion & Rollback APIs."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import current_user
from app.db.database import get_db
from app.models.ml_lifecycle import (
    ModelPromotionRecord,
    ModelRegistry,
    ModelVersion,
    TrainingJob,
    utcnow,
)
from app.models.user import User
from app.services.ml_lifecycle import (
    approve_candidate_version,
    bootstrap_model_registry,
    evaluate_model_drift,
    get_or_create_scheduler_config,
    promote_model_version,
    reject_candidate_version,
    rollback_model_version,
    run_candidate_training,
)
from app.services.training_scheduler import training_scheduler

router = APIRouter(prefix="/api/ml", tags=["ML Model Lifecycle"])


def admin_only(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(
            403, "Administrator privileges required for ML lifecycle mutations."
        )
    return user


class DecisionBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class PromoteBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    expected_current_version: str | None = None


class RollbackBody(BaseModel):
    target_version: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=3, max_length=500)


class SchedulerConfigPatch(BaseModel):
    training_enabled: bool | None = None
    start_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    end_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    timezone: str | None = Field(default=None, max_length=64)
    check_interval_seconds: int | None = Field(default=None, ge=10, le=86400)
    min_idle_seconds: int | None = Field(default=None, ge=0, le=86400)
    cpu_threshold_pct: float | None = Field(default=None, ge=5.0, le=95.0)
    ram_threshold_pct: float | None = Field(default=None, ge=10.0, le=95.0)
    max_concurrent_jobs: int | None = Field(default=None, ge=1, le=2)


def _loads(raw: str | None) -> Any:
    try:
        return json.loads(raw or "{}")
    except Exception:
        return {}


def _serialize_registry(r: ModelRegistry) -> dict[str, Any]:
    return {
        "id": r.id,
        "model_name": r.model_name,
        "capability_type": r.capability_type,
        "is_retrainable": r.is_retrainable,
        "deployed_version": r.deployed_version,
        "latest_candidate_version": r.latest_candidate_version,
        "drift_status": r.drift_status,
        "last_trained_at": r.last_trained_at.isoformat() if r.last_trained_at else None,
        "last_evaluated_at": r.last_evaluated_at.isoformat() if r.last_evaluated_at else None,
        "last_successful_job_id": r.last_successful_job_id,
        "current_metrics": _loads(r.current_metrics_json),
        "notes": r.notes,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _serialize_version(v: ModelVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "model_name": v.model_name,
        "version": v.version,
        "model_type": v.model_type,
        "artifact_ref": f"model_registry/{v.model_name}/{v.version}",
        "artifact_checksum": v.artifact_checksum,
        "dataset_version": v.dataset_version,
        "feature_schema_version": v.feature_schema_version,
        "training_period": v.training_period,
        "source_provenance": _loads(v.source_provenance_json),
        "training_duration_sec": v.training_duration_sec,
        "metrics": _loads(v.metrics_json),
        "baseline_metrics": _loads(v.baseline_metrics_json),
        "acceptance_passed": v.acceptance_passed,
        "status": v.status,
        "env_metadata": _loads(v.env_metadata_json),
        "approved_by": v.approved_by,
        "approved_at": v.approved_at.isoformat() if v.approved_at else None,
        "deployed_at": v.deployed_at.isoformat() if v.deployed_at else None,
        "created_at": v.created_at.isoformat() if v.created_at else None,
    }


def _serialize_job(j: TrainingJob) -> dict[str, Any]:
    return {
        "id": j.id,
        "job_code": j.job_code,
        "model_name": j.model_name,
        "trigger_type": j.trigger_type,
        "status": j.status,
        "started_at": j.started_at.isoformat() if j.started_at else None,
        "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        "duration_sec": j.duration_sec,
        "postponement_reason": j.postponement_reason,
        "error_details": j.error_details,
        "logs": j.logs,
        "candidate_version": j.candidate_version,
        "triggered_by": j.triggered_by,
        "created_at": j.created_at.isoformat() if j.created_at else None,
    }


@router.get("/models")
def list_models(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    bootstrap_model_registry(db)
    rows = db.scalars(select(ModelRegistry).order_by(ModelRegistry.id.asc())).all()
    return [_serialize_registry(r) for r in rows]


@router.get("/models/pending-approval")
def list_pending_approval_candidates(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    bootstrap_model_registry(db)
    rows = db.scalars(
        select(ModelVersion)
        .where(ModelVersion.status.in_(("PENDING_APPROVAL", "APPROVED")))
        .order_by(ModelVersion.id.desc())
    ).all()
    return [_serialize_version(v) for v in rows]


@router.get("/models/{model_name}")
def get_model_detail(
    model_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    bootstrap_model_registry(db)
    reg = db.scalar(select(ModelRegistry).where(ModelRegistry.model_name == model_name))
    if reg is None:
        raise HTTPException(404, "Model not found")
    versions = db.scalars(
        select(ModelVersion)
        .where(ModelVersion.model_name == model_name)
        .order_by(ModelVersion.id.desc())
    ).all()
    history = db.scalars(
        select(ModelPromotionRecord)
        .where(ModelPromotionRecord.model_name == model_name)
        .order_by(ModelPromotionRecord.id.desc())
        .limit(20)
    ).all()
    payload = _serialize_registry(reg)
    payload["versions"] = [_serialize_version(v) for v in versions]
    payload["audit_history"] = [
        {
            "id": h.id,
            "action": h.action,
            "candidate_version": h.candidate_version,
            "previous_version": h.previous_version,
            "actor_user_id": h.actor_user_id,
            "reason": h.reason,
            "created_at": h.created_at.isoformat() if h.created_at else None,
        }
        for h in history
    ]
    return payload


@router.get("/models/{model_name}/versions")
def list_model_versions(
    model_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    bootstrap_model_registry(db)
    rows = db.scalars(
        select(ModelVersion)
        .where(ModelVersion.model_name == model_name)
        .order_by(ModelVersion.id.desc())
    ).all()
    return [_serialize_version(v) for v in rows]


@router.get("/training/jobs")
def list_training_jobs(
    model_name: str | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    query = select(TrainingJob)
    if model_name:
        query = query.where(TrainingJob.model_name == model_name)
    if status:
        query = query.where(TrainingJob.status == status)
    rows = db.scalars(
        query.order_by(TrainingJob.id.desc()).offset(offset).limit(limit)
    ).all()
    return [_serialize_job(j) for j in rows]


@router.get("/training/jobs/{job_id}")
def get_training_job(
    job_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    job = db.get(TrainingJob, job_id)
    if job is None:
        raise HTTPException(404, "Training job not found")
    return _serialize_job(job)


@router.post("/training/{model_name}/start", status_code=201)
def start_manual_training(
    model_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(admin_only),
) -> dict[str, Any]:
    job = run_candidate_training(
        db, model_name=model_name, trigger_type="MANUAL", actor=user
    )
    return _serialize_job(job)


@router.post("/training/jobs/{job_id}/cancel")
def cancel_training_job(
    job_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(admin_only),
) -> dict[str, Any]:
    job = db.get(TrainingJob, job_id)
    if job is None:
        raise HTTPException(404, "Training job not found")
    if job.status not in {"PENDING", "RUNNING"}:
        raise HTTPException(409, f"Cannot cancel job in status '{job.status}'")
    job.status = "CANCELLED"
    job.completed_at = utcnow()
    db.commit()
    db.refresh(job)
    return _serialize_job(job)


@router.get("/monitoring")
def get_all_monitoring(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    bootstrap_model_registry(db)
    rows = db.scalars(select(ModelRegistry).order_by(ModelRegistry.id.asc())).all()
    return [_serialize_registry(r) for r in rows]


@router.get("/monitoring/drift")
def get_drift_overview(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, Any]]:
    bootstrap_model_registry(db)
    rows = db.scalars(select(ModelRegistry).order_by(ModelRegistry.id.asc())).all()
    return [evaluate_model_drift(db, model_name=r.model_name) for r in rows]


@router.get("/monitoring/{model_name}")
def get_model_monitoring(
    model_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    return evaluate_model_drift(db, model_name=model_name)


@router.post("/models/{model_name}/versions/{version}/approve")
def approve_candidate(
    model_name: str,
    version: str,
    body: DecisionBody,
    db: Session = Depends(get_db),
    user: User = Depends(admin_only),
) -> dict[str, Any]:
    mv = approve_candidate_version(
        db, model_name=model_name, version=version, actor=user, reason=body.reason
    )
    return _serialize_version(mv)


@router.post("/models/{model_name}/versions/{version}/reject")
def reject_candidate(
    model_name: str,
    version: str,
    body: DecisionBody,
    db: Session = Depends(get_db),
    user: User = Depends(admin_only),
) -> dict[str, Any]:
    mv = reject_candidate_version(
        db, model_name=model_name, version=version, actor=user, reason=body.reason
    )
    return _serialize_version(mv)


@router.post("/models/{model_name}/versions/{version}/promote")
def promote_candidate(
    model_name: str,
    version: str,
    body: PromoteBody,
    db: Session = Depends(get_db),
    user: User = Depends(admin_only),
) -> dict[str, Any]:
    mv = promote_model_version(
        db,
        model_name=model_name,
        version=version,
        actor=user,
        reason=body.reason,
        expected_current_version=body.expected_current_version,
    )
    return _serialize_version(mv)


@router.post("/models/{model_name}/rollback")
def rollback_model(
    model_name: str,
    body: RollbackBody,
    db: Session = Depends(get_db),
    user: User = Depends(admin_only),
) -> dict[str, Any]:
    mv = rollback_model_version(
        db,
        model_name=model_name,
        target_version=body.target_version,
        actor=user,
        reason=body.reason,
    )
    return _serialize_version(mv)


@router.get("/scheduler/status")
def get_scheduler_status(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    cfg = get_or_create_scheduler_config(db)
    return {
        "training_enabled": cfg.training_enabled,
        "start_time": cfg.start_time,
        "end_time": cfg.end_time,
        "timezone": cfg.timezone,
        "check_interval_seconds": cfg.check_interval_seconds,
        "min_idle_seconds": cfg.min_idle_seconds,
        "cpu_threshold_pct": cfg.cpu_threshold_pct,
        "ram_threshold_pct": cfg.ram_threshold_pct,
        "max_concurrent_jobs": cfg.max_concurrent_jobs,
        "last_check_at": cfg.last_check_at.isoformat() if cfg.last_check_at else None,
        "last_postponement_reason": cfg.last_postponement_reason,
        "runtime": training_scheduler.status(),
    }


@router.patch("/scheduler/config")
def patch_scheduler_config(
    body: SchedulerConfigPatch,
    db: Session = Depends(get_db),
    user: User = Depends(admin_only),
) -> dict[str, Any]:
    cfg = get_or_create_scheduler_config(db)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(cfg, k, v)
    cfg.updated_at = utcnow()
    db.commit()
    db.refresh(cfg)
    return get_scheduler_status(db=db, user=user)
