"""Stage 2 security correction: add assigned_warehouse_id scope to users.

Revision ID: i9d0e1f2a3b4
Revises: h8c9d0e1f2a3
Create Date: 2026-12-18 05:55:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "i9d0e1f2a3b4"
down_revision = "h8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("assigned_warehouse_id", sa.Integer(), nullable=True)
        )
        batch_op.create_index(
            "ix_users_assigned_warehouse_id", ["assigned_warehouse_id"], unique=False
        )
        batch_op.create_foreign_key(
            "fk_users_assigned_warehouse_id_warehouses",
            "warehouses",
            ["assigned_warehouse_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint(
            "fk_users_assigned_warehouse_id_warehouses", type_="foreignkey"
        )
        batch_op.drop_index("ix_users_assigned_warehouse_id")
        batch_op.drop_column("assigned_warehouse_id")
