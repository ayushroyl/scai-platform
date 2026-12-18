"""Stage 6: Chain-of-custody fields, ETA revision tracking, and CustomerDeliveryConfirmation.

Revision ID: m3b4c5d6e7f8
Revises: l2a3b4c5d6e7
Create Date: 2026-12-18 10:35:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "m3b4c5d6e7f8"
down_revision = "l2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customer_orders") as batch_op:
        batch_op.add_column(
            sa.Column("eta_revision_reason", sa.String(255), nullable=True)
        )
        batch_op.add_column(
            sa.Column("eta_revised_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(sa.Column("eta_source", sa.String(64), nullable=True))

    with op.batch_alter_table("shipment_events") as batch_op:
        batch_op.add_column(sa.Column("event_type", sa.String(40), nullable=True))
        batch_op.add_column(sa.Column("actor_role", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("latitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("longitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("manifest_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("receipt_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("verification_status", sa.String(24), nullable=True)
        )
        batch_op.add_column(sa.Column("event_source", sa.String(32), nullable=True))
        batch_op.add_column(
            sa.Column(
                "is_customer_visible",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )
        batch_op.create_index("ix_shipment_events_event_type", ["event_type"])

    op.create_table(
        "customer_delivery_confirmations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey("customer_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "shipment_id", sa.Integer(), sa.ForeignKey("shipments.id"), nullable=True
        ),
        sa.Column(
            "customer_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("confirmation_status", sa.String(32), nullable=False),
        sa.Column(
            "reported_good_qty", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "reported_damaged_qty", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "reported_missing_qty", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "discrepancy_flagged",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "confirmation_status IN ('CONFIRMED_OK','QUANTITY_DISCREPANCY','DAMAGED_GOODS','INCOMPLETE_DELIVERY')",
            name="ck_cust_deliv_status",
        ),
        sa.CheckConstraint("reported_good_qty >= 0", name="ck_cust_deliv_good"),
        sa.CheckConstraint("reported_damaged_qty >= 0", name="ck_cust_deliv_dmg"),
        sa.CheckConstraint("reported_missing_qty >= 0", name="ck_cust_deliv_miss"),
    )
    op.create_index(
        "ix_customer_delivery_confirmations_order_id",
        "customer_delivery_confirmations",
        ["order_id"],
    )
    op.create_index(
        "ix_customer_delivery_confirmations_shipment_id",
        "customer_delivery_confirmations",
        ["shipment_id"],
    )
    op.create_index(
        "ix_customer_delivery_confirmations_customer_user_id",
        "customer_delivery_confirmations",
        ["customer_user_id"],
    )
    op.create_index(
        "ix_customer_delivery_confirmations_confirmation_status",
        "customer_delivery_confirmations",
        ["confirmation_status"],
    )
    op.create_index(
        "ix_customer_delivery_confirmations_created_at",
        "customer_delivery_confirmations",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_customer_delivery_confirmations_created_at",
        table_name="customer_delivery_confirmations",
    )
    op.drop_index(
        "ix_customer_delivery_confirmations_confirmation_status",
        table_name="customer_delivery_confirmations",
    )
    op.drop_index(
        "ix_customer_delivery_confirmations_customer_user_id",
        table_name="customer_delivery_confirmations",
    )
    op.drop_index(
        "ix_customer_delivery_confirmations_shipment_id",
        table_name="customer_delivery_confirmations",
    )
    op.drop_index(
        "ix_customer_delivery_confirmations_order_id",
        table_name="customer_delivery_confirmations",
    )
    op.drop_table("customer_delivery_confirmations")

    with op.batch_alter_table("shipment_events") as batch_op:
        batch_op.drop_index("ix_shipment_events_event_type")
        batch_op.drop_column("is_customer_visible")
        batch_op.drop_column("event_source")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("receipt_id")
        batch_op.drop_column("manifest_id")
        batch_op.drop_column("longitude")
        batch_op.drop_column("latitude")
        batch_op.drop_column("actor_role")
        batch_op.drop_column("event_type")

    with op.batch_alter_table("customer_orders") as batch_op:
        batch_op.drop_column("eta_source")
        batch_op.drop_column("eta_revised_at")
        batch_op.drop_column("eta_revision_reason")
