"""Stage 1: Six-role user constraint (add driver) and shipment driver assignment.

Revision ID: h8c9d0e1f2a3
Revises: g7b8c9d0e1f2
Create Date: 2026-12-18 05:15:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "h8c9d0e1f2a3"
down_revision = "g7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")
        batch_op.create_check_constraint(
            "ck_users_role",
            "role IN ('admin','operator','driver','distributor','customer','viewer')",
        )

    with op.batch_alter_table("shipments") as batch_op:
        batch_op.add_column(sa.Column("assigned_driver_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            "ix_shipments_assigned_driver_id", ["assigned_driver_id"], unique=False
        )
        batch_op.create_foreign_key(
            "fk_shipments_assigned_driver_id_users",
            "users",
            ["assigned_driver_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("shipments") as batch_op:
        batch_op.drop_constraint(
            "fk_shipments_assigned_driver_id_users", type_="foreignkey"
        )
        batch_op.drop_index("ix_shipments_assigned_driver_id")
        batch_op.drop_column("assigned_driver_id")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")
        batch_op.create_check_constraint(
            "ck_users_role",
            "role IN ('admin','operator','distributor','customer','viewer')",
        )
