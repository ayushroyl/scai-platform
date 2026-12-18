"""Phase 9: ML Model Registry, Versions, Training Jobs, Promotions, and Scheduler Config.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-18 02:50:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_registry",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("model_name", sa.String(80), nullable=False),
        sa.Column(
            "capability_type",
            sa.String(32),
            nullable=False,
            server_default="ML_SUPERVISED",
        ),
        sa.Column(
            "is_retrainable", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("deployed_version", sa.String(64), nullable=True),
        sa.Column("latest_candidate_version", sa.String(64), nullable=True),
        sa.Column(
            "drift_status", sa.String(24), nullable=False, server_default="NORMAL"
        ),
        sa.Column("last_trained_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_successful_job_id", sa.Integer(), nullable=True),
        sa.Column("next_scheduled_check", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "current_metrics_json", sa.Text(), nullable=False, server_default="{}"
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "drift_status IN ('NORMAL','WARNING','CRITICAL','INSUFFICIENT_DATA')",
            name="ck_model_reg_drift_status",
        ),
    )
    op.create_index("ix_model_registry_model_name", "model_registry", ["model_name"], unique=True)
    op.create_index("ix_model_registry_drift_status", "model_registry", ["drift_status"])

    op.create_table(
        "model_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("model_name", sa.String(80), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("model_type", sa.String(80), nullable=False),
        sa.Column("artifact_dir", sa.String(255), nullable=False),
        sa.Column("artifact_checksum", sa.String(128), nullable=False),
        sa.Column(
            "dataset_version",
            sa.String(80),
            nullable=False,
            server_default="operational_v1",
        ),
        sa.Column(
            "feature_schema_version",
            sa.String(40),
            nullable=False,
            server_default="v1",
        ),
        sa.Column("training_period", sa.String(120), nullable=False, server_default=""),
        sa.Column(
            "source_provenance_json", sa.Text(), nullable=False, server_default="{}"
        ),
        sa.Column(
            "training_duration_sec", sa.Float(), nullable=False, server_default="0.0"
        ),
        sa.Column("metrics_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "baseline_metrics_json", sa.Text(), nullable=False, server_default="{}"
        ),
        sa.Column(
            "acceptance_passed", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "status", sa.String(24), nullable=False, server_default="REGISTERED"
        ),
        sa.Column("env_metadata_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "training_config_json", sa.Text(), nullable=False, server_default="{}"
        ),
        sa.Column(
            "approved_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("model_name", "version", name="uq_model_version"),
        sa.CheckConstraint(
            "status IN ('REGISTERED','TRAINING','EVALUATING','PENDING_APPROVAL',"
            "'APPROVED','DEPLOYED','REJECTED','FAILED','ARCHIVED','ROLLED_BACK')",
            name="ck_model_ver_status",
        ),
    )
    op.create_index("ix_model_versions_model_name", "model_versions", ["model_name"])
    op.create_index("ix_model_versions_version", "model_versions", ["version"])
    op.create_index("ix_model_versions_status", "model_versions", ["status"])

    op.create_table(
        "training_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_code", sa.String(64), nullable=False),
        sa.Column("model_name", sa.String(80), nullable=False),
        sa.Column(
            "trigger_type", sa.String(32), nullable=False, server_default="MANUAL"
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_sec", sa.Float(), nullable=True),
        sa.Column("cpu_pct", sa.Float(), nullable=True),
        sa.Column("ram_pct", sa.Float(), nullable=True),
        sa.Column("postponement_reason", sa.Text(), nullable=True),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("logs", sa.Text(), nullable=True),
        sa.Column("candidate_version", sa.String(64), nullable=True),
        sa.Column(
            "triggered_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','RUNNING','COMPLETED','FAILED','CANCELLED',"
            "'POSTPONED','SKIPPED_INSUFFICIENT_DATA')",
            name="ck_training_job_status",
        ),
    )
    op.create_index("ix_training_jobs_job_code", "training_jobs", ["job_code"], unique=True)
    op.create_index("ix_training_jobs_model_name", "training_jobs", ["model_name"])
    op.create_index("ix_training_jobs_status", "training_jobs", ["status"])

    op.create_table(
        "model_promotion_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("model_name", sa.String(80), nullable=False),
        sa.Column("candidate_version", sa.String(64), nullable=False),
        sa.Column("previous_version", sa.String(64), nullable=True),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column(
            "actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("artifact_checksum", sa.String(128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "action IN ('APPROVE','REJECT','PROMOTE','ROLLBACK')",
            name="ck_promotion_action",
        ),
    )
    op.create_index(
        "ix_model_promotion_records_model_name", "model_promotion_records", ["model_name"]
    )
    op.create_index(
        "ix_model_promotion_records_action", "model_promotion_records", ["action"]
    )

    op.create_table(
        "training_scheduler_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "training_enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("start_time", sa.String(10), nullable=False, server_default="00:00"),
        sa.Column("end_time", sa.String(10), nullable=False, server_default="04:00"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column(
            "check_interval_seconds", sa.Integer(), nullable=False, server_default="300"
        ),
        sa.Column(
            "min_idle_seconds", sa.Integer(), nullable=False, server_default="600"
        ),
        sa.Column(
            "cpu_threshold_pct", sa.Float(), nullable=False, server_default="40.0"
        ),
        sa.Column(
            "ram_threshold_pct", sa.Float(), nullable=False, server_default="70.0"
        ),
        sa.Column(
            "max_concurrent_jobs", sa.Integer(), nullable=False, server_default="1"
        ),
        sa.Column("last_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_postponement_reason", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("training_scheduler_config")
    op.drop_table("model_promotion_records")
    op.drop_table("training_jobs")
    op.drop_table("model_versions")
    op.drop_table("model_registry")
