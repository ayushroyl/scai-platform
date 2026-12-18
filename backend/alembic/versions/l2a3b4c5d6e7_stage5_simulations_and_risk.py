"""Stage 5: Create simulation_runs table for isolated What-if Simulator.

Revision ID: l2a3b4c5d6e7
Revises: k1f2a3b4c5d6
Create Date: 2026-12-18 10:25:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "l2a3b4c5d6e7"
down_revision = "k1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("simulation_code", sa.String(64), nullable=False, unique=True),
        sa.Column("scenario_type", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column(
            "warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id"), nullable=True
        ),
        sa.Column("input_params_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("snapshot_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("baseline_refs_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("model_versions_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "engine_version",
            sa.String(32),
            nullable=False,
            server_default="scai-sim-v1.0",
        ),
        sa.Column("results_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("assumptions_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("warnings_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(20), nullable=False, server_default="COMPLETED"),
        sa.Column(
            "is_simulated", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "scenario_type IN ('TRANSPORTATION_CALAMITY','DISTRIBUTOR_FAILURE',"
            "'DEMAND_SPIKE','WAREHOUSE_LOSS','SUPPLIER_DELAY','COMBINED')",
            name="ck_sim_scenario_type",
        ),
        sa.CheckConstraint("status IN ('COMPLETED','FAILED')", name="ck_sim_status"),
    )
    op.create_index(
        "ix_simulation_runs_simulation_code",
        "simulation_runs",
        ["simulation_code"],
        unique=True,
    )
    op.create_index(
        "ix_simulation_runs_scenario_type", "simulation_runs", ["scenario_type"]
    )
    op.create_index(
        "ix_simulation_runs_warehouse_id", "simulation_runs", ["warehouse_id"]
    )
    op.create_index("ix_simulation_runs_status", "simulation_runs", ["status"])
    op.create_index("ix_simulation_runs_created_by", "simulation_runs", ["created_by"])
    op.create_index("ix_simulation_runs_created_at", "simulation_runs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_simulation_runs_created_at", table_name="simulation_runs")
    op.drop_index("ix_simulation_runs_created_by", table_name="simulation_runs")
    op.drop_index("ix_simulation_runs_status", table_name="simulation_runs")
    op.drop_index("ix_simulation_runs_warehouse_id", table_name="simulation_runs")
    op.drop_index("ix_simulation_runs_scenario_type", table_name="simulation_runs")
    op.drop_index("ix_simulation_runs_simulation_code", table_name="simulation_runs")
    op.drop_table("simulation_runs")
