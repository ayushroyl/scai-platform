"""SQLAlchemy models for ML Model Registry, Versions, Training Jobs, Promotions, and Scheduler Config."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ModelRegistry(Base):
    __tablename__ = "model_registry"
    __table_args__ = (
        CheckConstraint(
            "drift_status IN ('NORMAL','WARNING','CRITICAL','INSUFFICIENT_DATA')",
            name="ck_model_reg_drift_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    model_name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    capability_type: Mapped[str] = mapped_column(String(32), default="ML_SUPERVISED")
    is_retrainable: Mapped[bool] = mapped_column(Boolean, default=True)
    deployed_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latest_candidate_version: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    drift_status: Mapped[str] = mapped_column(
        String(24), default="NORMAL", index=True
    )
    last_trained_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_successful_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_scheduled_check: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("model_name", "version", name="uq_model_version"),
        CheckConstraint(
            "status IN ('REGISTERED','TRAINING','EVALUATING','PENDING_APPROVAL',"
            "'APPROVED','DEPLOYED','REJECTED','FAILED','ARCHIVED','ROLLED_BACK')",
            name="ck_model_ver_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    model_name: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[str] = mapped_column(String(64), index=True)
    model_type: Mapped[str] = mapped_column(String(80))
    artifact_dir: Mapped[str] = mapped_column(String(255))
    artifact_checksum: Mapped[str] = mapped_column(String(128))
    dataset_version: Mapped[str] = mapped_column(String(80), default="operational_v1")
    feature_schema_version: Mapped[str] = mapped_column(String(40), default="v1")
    training_period: Mapped[str] = mapped_column(String(120), default="")
    source_provenance_json: Mapped[str] = mapped_column(Text, default="{}")
    training_duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    baseline_metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    acceptance_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(
        String(24), default="REGISTERED", index=True
    )
    env_metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    training_config_json: Mapped[str] = mapped_column(Text, default="{}")
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deployed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class TrainingJob(Base):
    __tablename__ = "training_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','RUNNING','COMPLETED','FAILED','CANCELLED',"
            "'POSTPONED','SKIPPED_INSUFFICIENT_DATA')",
            name="ck_training_job_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    model_name: Mapped[str] = mapped_column(String(80), index=True)
    trigger_type: Mapped[str] = mapped_column(String(32), default="MANUAL")
    status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    cpu_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    ram_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    postponement_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    logs: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    triggered_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class ModelPromotionRecord(Base):
    __tablename__ = "model_promotion_records"
    __table_args__ = (
        CheckConstraint(
            "action IN ('APPROVE','REJECT','PROMOTE','ROLLBACK')",
            name="ck_promotion_action",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    model_name: Mapped[str] = mapped_column(String(80), index=True)
    candidate_version: Mapped[str] = mapped_column(String(64))
    previous_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(20), index=True)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    artifact_checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class TrainingSchedulerConfig(Base):
    __tablename__ = "training_scheduler_config"

    id: Mapped[int] = mapped_column(primary_key=True)
    training_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    start_time: Mapped[str] = mapped_column(String(10), default="00:00")
    end_time: Mapped[str] = mapped_column(String(10), default="04:00")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    check_interval_seconds: Mapped[int] = mapped_column(Integer, default=300)
    min_idle_seconds: Mapped[int] = mapped_column(Integer, default=600)
    cpu_threshold_pct: Mapped[float] = mapped_column(Float, default=40.0)
    ram_threshold_pct: Mapped[float] = mapped_column(Float, default=70.0)
    max_concurrent_jobs: Mapped[int] = mapped_column(Integer, default=1)
    last_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_postponement_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
