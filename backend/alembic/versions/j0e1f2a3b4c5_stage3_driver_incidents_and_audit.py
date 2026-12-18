"""Stage 3: Driver incident reporting fields, lifecycle statuses, and DisruptionAuditLog table.

Revision ID: j0e1f2a3b4c5
Revises: i9d0e1f2a3b4
Create Date: 2026-12-18 09:45:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "j0e1f2a3b4c5"
down_revision = "i9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("disruption_events") as batch_op:
        batch_op.drop_constraint("ck_disruption_lifecycle_status", type_="check")
        batch_op.create_check_constraint(
            "ck_disruption_lifecycle_status",
            "lifecycle_status IN ('SUBMITTED','ACKNOWLEDGED','INVESTIGATING',"
            "'REPORTED','UNDER_INVESTIGATION','VERIFIED','ANALYSING',"
            "'RECOVERY_PLANNING','AWAITING_APPROVAL','RECOVERY_APPROVED','RECOVERY_IN_PROGRESS',"
            "'RESOLVED','CLOSED','REJECTED')",
        )
        batch_op.add_column(sa.Column("acknowledged_by", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "cargo_affected", sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )
        batch_op.add_column(
            sa.Column(
                "can_continue", sa.Boolean(), nullable=False, server_default=sa.true()
            )
        )
        batch_op.add_column(sa.Column("location_status", sa.String(32), nullable=True))
        batch_op.add_column(
            sa.Column("evidence_filename", sa.String(255), nullable=True)
        )
        batch_op.add_column(
            sa.Column("evidence_mime_type", sa.String(100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("evidence_size_bytes", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("evidence_storage_key", sa.String(255), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_disruption_events_acknowledged_by_users",
            "users",
            ["acknowledged_by"],
            ["id"],
        )

    op.create_table(
        "disruption_audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "disruption_id",
            sa.Integer(),
            sa.ForeignKey("disruption_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_status", sa.String(30), nullable=True),
        sa.Column("new_status", sa.String(30), nullable=False),
        sa.Column(
            "acting_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_disruption_audit_logs_disruption_id",
        "disruption_audit_logs",
        ["disruption_id"],
    )
    op.create_index(
        "ix_disruption_audit_logs_new_status",
        "disruption_audit_logs",
        ["new_status"],
    )
    op.create_index(
        "ix_disruption_audit_logs_acting_user_id",
        "disruption_audit_logs",
        ["acting_user_id"],
    )
    op.create_index(
        "ix_disruption_audit_logs_created_at",
        "disruption_audit_logs",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_disruption_audit_logs_created_at", table_name="disruption_audit_logs")
    op.drop_index("ix_disruption_audit_logs_acting_user_id", table_name="disruption_audit_logs")
    op.drop_index("ix_disruption_audit_logs_new_status", table_name="disruption_audit_logs")
    op.drop_index("ix_disruption_audit_logs_disruption_id", table_name="disruption_audit_logs")
    op.drop_table("disruption_audit_logs")

    with op.batch_alter_table("disruption_events") as batch_op:
        batch_op.drop_constraint(
            "fk_disruption_events_acknowledged_by_users", type_="foreignkey"
        )
        batch_op.drop_column("evidence_storage_key")
        batch_op.drop_column("evidence_size_bytes")
        batch_op.drop_column("evidence_mime_type")
        batch_op.drop_column("evidence_filename")
        batch_op.drop_column("location_status")
        batch_op.drop_column("can_continue")
        batch_op.drop_column("cargo_affected")
        batch_op.drop_column("acknowledged_at")
        batch_op.drop_column("acknowledged_by")
        batch_op.drop_constraint("ck_disruption_lifecycle_status", type_="check")
        batch_op.create_check_constraint(
            "ck_disruption_lifecycle_status",
            "lifecycle_status IN ('REPORTED','UNDER_INVESTIGATION','VERIFIED','ANALYSING',"
            "'RECOVERY_PLANNING','AWAITING_APPROVAL','RECOVERY_APPROVED','RECOVERY_IN_PROGRESS',"
            "'RESOLVED','CLOSED','REJECTED')",
        )
