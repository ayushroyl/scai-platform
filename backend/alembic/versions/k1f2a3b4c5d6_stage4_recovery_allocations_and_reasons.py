"""Stage 4: Add recovery allocations_json, explanation_json, and decision_reason to recovery_plan_options.

Revision ID: k1f2a3b4c5d6
Revises: j0e1f2a3b4c5
Create Date: 2026-12-18 10:05:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "k1f2a3b4c5d6"
down_revision = "j0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("recovery_plan_options") as batch_op:
        batch_op.add_column(sa.Column("allocations_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("explanation_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("decision_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("recovery_plan_options") as batch_op:
        batch_op.drop_column("decision_reason")
        batch_op.drop_column("explanation_json")
        batch_op.drop_column("allocations_json")
