"""phase6_disruption_recovery

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-18 02:02:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("disruption_events") as batch_op:
        batch_op.add_column(
            sa.Column("title", sa.String(200), nullable=False, server_default="Supply Chain Disruption")
        )
        batch_op.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("source", sa.String(64), nullable=False, server_default="operator_report")
        )
        batch_op.add_column(sa.Column("warehouse_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("distributor_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("lifecycle_status", sa.String(30), nullable=False, server_default="REPORTED")
        )
        batch_op.add_column(sa.Column("affected_location", sa.String(200), nullable=True))
        batch_op.add_column(sa.Column("confidence_level", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("idempotency_key", sa.String(128), nullable=True))
        batch_op.add_column(sa.Column("verified_by", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("assigned_operator_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("resolution_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("estimated_end_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key("fk_disr_wh", "warehouses", ["warehouse_id"], ["id"])
        batch_op.create_foreign_key("fk_disr_dist", "partner_distributors", ["distributor_id"], ["id"])
        batch_op.create_foreign_key("fk_disr_ver_by", "users", ["verified_by"], ["id"])
        batch_op.create_foreign_key("fk_disr_assign", "users", ["assigned_operator_id"], ["id"])
        batch_op.create_check_constraint(
            "ck_disruption_lifecycle_status",
            "lifecycle_status IN ('REPORTED','UNDER_INVESTIGATION','VERIFIED','ANALYSING',"
            "'RECOVERY_PLANNING','AWAITING_APPROVAL','RECOVERY_APPROVED','RECOVERY_IN_PROGRESS',"
            "'RESOLVED','CLOSED','REJECTED')",
        )
        batch_op.create_index("ix_disruption_events_warehouse_id", ["warehouse_id"])
        batch_op.create_index("ix_disruption_events_distributor_id", ["distributor_id"])
        batch_op.create_index("ix_disruption_events_lifecycle_status", ["lifecycle_status"])
        batch_op.create_index("ix_disruption_events_idempotency_key", ["idempotency_key"], unique=True)

    op.create_table(
        "recovery_plan_options",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_code", sa.String(64), nullable=False),
        sa.Column(
            "disruption_id",
            sa.Integer(),
            sa.ForeignKey("disruption_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("strategy_type", sa.String(50), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source_distributor_id", sa.Integer(), sa.ForeignKey("partner_distributors.id"), nullable=True),
        sa.Column("source_warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=True),
        sa.Column("replacement_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("remaining_shortage_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_recovery_hours", sa.Float(), nullable=True),
        sa.Column("estimated_cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("reliability_score", sa.Float(), nullable=True),
        sa.Column("recovery_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("scoring_weights_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("limitations_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("approval_status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("approved_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("approval_status IN ('PENDING','APPROVED','REJECTED')", name="ck_rec_plan_approval"),
        sa.CheckConstraint("replacement_qty >= 0", name="ck_rec_plan_rep_qty"),
        sa.CheckConstraint("remaining_shortage_qty >= 0", name="ck_rec_plan_rem_qty"),
    )
    op.create_index("ix_rec_plan_code", "recovery_plan_options", ["plan_code"], unique=True)
    op.create_index("ix_rec_plan_disr", "recovery_plan_options", ["disruption_id"])
    op.create_index("ix_rec_plan_strategy", "recovery_plan_options", ["strategy_type"])
    op.create_index("ix_rec_plan_status", "recovery_plan_options", ["approval_status"])

    op.create_table(
        "recovery_executions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("execution_code", sa.String(64), nullable=False),
        sa.Column(
            "disruption_id",
            sa.Integer(),
            sa.ForeignKey("disruption_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "plan_option_id",
            sa.Integer(),
            sa.ForeignKey("recovery_plan_options.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("recovered_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("remaining_shortage_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sourcing_request_id", sa.Integer(), sa.ForeignKey("backup_sourcing_requests.id"), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("executed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING','IN_PROGRESS','COMPLETED','PARTIAL','FAILED','CANCELLED','ROLLED_BACK')",
            name="ck_rec_exec_status",
        ),
        sa.CheckConstraint("recovered_qty >= 0", name="ck_rec_exec_rec_qty"),
        sa.CheckConstraint("remaining_shortage_qty >= 0", name="ck_rec_exec_rem_qty"),
    )
    op.create_index("ix_rec_exec_code", "recovery_executions", ["execution_code"], unique=True)
    op.create_index("ix_rec_exec_disr", "recovery_executions", ["disruption_id"])
    op.create_index("ix_rec_exec_plan", "recovery_executions", ["plan_option_id"], unique=True)
    op.create_index("ix_rec_exec_status", "recovery_executions", ["status"])
    op.create_index("ix_rec_exec_idem", "recovery_executions", ["idempotency_key"], unique=True)


def downgrade() -> None:
    op.drop_table("recovery_executions")
    op.drop_table("recovery_plan_options")
    with op.batch_alter_table("disruption_events") as batch_op:
        batch_op.drop_index("ix_disruption_events_idempotency_key")
        batch_op.drop_index("ix_disruption_events_lifecycle_status")
        batch_op.drop_index("ix_disruption_events_distributor_id")
        batch_op.drop_index("ix_disruption_events_warehouse_id")
        batch_op.drop_constraint("ck_disruption_lifecycle_status", type_="check")
        batch_op.drop_constraint("fk_disr_assign", type_="foreignkey")
        batch_op.drop_constraint("fk_disr_ver_by", type_="foreignkey")
        batch_op.drop_constraint("fk_disr_dist", type_="foreignkey")
        batch_op.drop_constraint("fk_disr_wh", type_="foreignkey")
        batch_op.drop_column("estimated_end_at")
        batch_op.drop_column("resolution_notes")
        batch_op.drop_column("assigned_operator_id")
        batch_op.drop_column("verified_at")
        batch_op.drop_column("verified_by")
        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("confidence_level")
        batch_op.drop_column("affected_location")
        batch_op.drop_column("lifecycle_status")
        batch_op.drop_column("distributor_id")
        batch_op.drop_column("warehouse_id")
        batch_op.drop_column("source")
        batch_op.drop_column("description")
        batch_op.drop_column("title")
