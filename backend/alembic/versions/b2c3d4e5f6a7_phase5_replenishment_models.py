"""phase5_replenishment_models

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-18 01:46:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "replenishment_recommendations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("recommendation_code", sa.String(64), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id"), nullable=False),
        sa.Column("on_hand_qty", sa.Integer(), nullable=False),
        sa.Column("reserved_qty", sa.Integer(), nullable=False),
        sa.Column("damaged_qty", sa.Integer(), nullable=False),
        sa.Column("available_qty", sa.Integer(), nullable=False),
        sa.Column("eligible_incoming_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("forecast_daily_demand", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("forecast_horizon_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("forecast_demand_total", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column(
            "forecast_source", sa.String(100), nullable=False, server_default="operational_fallback"
        ),
        sa.Column("safety_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "safety_stock_method", sa.String(40), nullable=False, server_default="fallback_policy"
        ),
        sa.Column("reorder_point", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("eoq", sa.Integer(), nullable=True),
        sa.Column("recommended_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("suggested_supplier_ref", sa.String(120), nullable=True),
        sa.Column(
            "suggested_distributor_id",
            sa.Integer(),
            sa.ForeignKey("partner_distributors.id"),
            nullable=True,
        ),
        sa.Column("estimated_lead_time_days", sa.Integer(), nullable=True),
        sa.Column("estimated_cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("data_freshness", sa.String(80), nullable=False, server_default="live_operational"),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(30), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column(
            "purchase_order_id",
            sa.Integer(),
            sa.ForeignKey("purchase_orders.id"),
            nullable=True,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("approved_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("on_hand_qty >= 0", name="ck_rep_on_hand"),
        sa.CheckConstraint("reserved_qty >= 0", name="ck_rep_reserved"),
        sa.CheckConstraint("damaged_qty >= 0", name="ck_rep_damaged"),
        sa.CheckConstraint("available_qty >= 0", name="ck_rep_available"),
        sa.CheckConstraint("eligible_incoming_qty >= 0", name="ck_rep_incoming"),
        sa.CheckConstraint("recommended_qty >= 0", name="ck_rep_recommended_qty"),
        sa.CheckConstraint(
            "status IN ('GENERATED','PENDING_REVIEW','APPROVED','REJECTED',"
            "'PURCHASE_ORDER_CREATED','PARTIALLY_RECEIVED','RECEIVED','CANCELLED','EXPIRED')",
            name="ck_rep_status",
        ),
    )
    op.create_index("ix_rep_rec_code", "replenishment_recommendations", ["recommendation_code"], unique=True)
    op.create_index("ix_rep_rec_product", "replenishment_recommendations", ["product_id"])
    op.create_index("ix_rep_rec_warehouse", "replenishment_recommendations", ["warehouse_id"])
    op.create_index("ix_rep_rec_status", "replenishment_recommendations", ["status"])
    op.create_index("ix_rep_rec_po", "replenishment_recommendations", ["purchase_order_id"])
    op.create_index("ix_rep_rec_idem", "replenishment_recommendations", ["idempotency_key"], unique=True)
    op.create_index("ix_rep_rec_created", "replenishment_recommendations", ["created_at"])

    op.create_table(
        "purchase_order_receipts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("receipt_code", sa.String(64), nullable=False),
        sa.Column(
            "purchase_order_id",
            sa.Integer(),
            sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("received_qty", sa.Integer(), nullable=False),
        sa.Column("damaged_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("received_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint("received_qty >= 0", name="ck_po_rcpt_good"),
        sa.CheckConstraint("damaged_qty >= 0", name="ck_po_rcpt_damaged"),
        sa.CheckConstraint("received_qty + damaged_qty > 0", name="ck_po_rcpt_nonzero"),
    )
    op.create_index("ix_po_rcpt_code", "purchase_order_receipts", ["receipt_code"], unique=True)
    op.create_index("ix_po_rcpt_po", "purchase_order_receipts", ["purchase_order_id"])
    op.create_index("ix_po_rcpt_idem", "purchase_order_receipts", ["idempotency_key"], unique=True)

    op.create_table(
        "replenishment_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("review_period_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("service_level_z", sa.Float(), nullable=False, server_default="1.65"),
        sa.Column("default_horizon_days", sa.Integer(), nullable=False, server_default="14"),
        sa.Column("auto_monitor_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_monitored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_monitor_summary", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("replenishment_configs")
    op.drop_table("purchase_order_receipts")
    op.drop_table("replenishment_recommendations")
