"""Phase 13: Shipment live GPS tracking, coordinates, customer delivery address, and replacement linkage.

Revision ID: g7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-18 04:45:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "g7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customer_orders") as batch_op:
        batch_op.add_column(sa.Column("delivery_address", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("delivery_lat", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("delivery_lng", sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column("delivery_location_source", sa.String(64), nullable=True)
        )

    with op.batch_alter_table("shipments") as batch_op:
        batch_op.add_column(sa.Column("origin_lat", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("origin_lng", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("destination_lat", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("destination_lng", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("location_source", sa.String(64), nullable=True))
        batch_op.add_column(
            sa.Column(
                "is_coordinates_verified",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column("revised_eta", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "gps_tracking_active",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(sa.Column("last_gps_lat", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("last_gps_lng", sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column("last_gps_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "is_replacement",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(sa.Column("parent_shipment_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("disruption_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("recovery_plan_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("backup_sourcing_request_id", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("partner_distributor_id", sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_shipments_parent_id", "shipments", ["parent_shipment_id"], ["id"]
        )
        batch_op.create_foreign_key(
            "fk_shipments_disruption_id", "disruption_events", ["disruption_id"], ["id"]
        )
        batch_op.create_foreign_key(
            "fk_shipments_recovery_plan_id",
            "recovery_plan_options",
            ["recovery_plan_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_shipments_bsr_id",
            "backup_sourcing_requests",
            ["backup_sourcing_request_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_shipments_distributor_id",
            "partner_distributors",
            ["partner_distributor_id"],
            ["id"],
        )
        batch_op.create_index("ix_shipments_is_replacement", ["is_replacement"])
        batch_op.create_index("ix_shipments_parent_shipment_id", ["parent_shipment_id"])

    op.create_table(
        "shipment_location_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "shipment_id",
            sa.Integer(),
            sa.ForeignKey("shipments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("accuracy_meters", sa.Float(), nullable=True),
        sa.Column("speed_kmh", sa.Float(), nullable=True),
        sa.Column(
            "source",
            sa.String(32),
            nullable=False,
            server_default="BROWSER_GEOLOCATION",
        ),
        sa.Column(
            "recorded_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "latitude >= -90 AND latitude <= 90", name="ck_gps_lat_range"
        ),
        sa.CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name="ck_gps_lng_range"
        ),
    )
    op.create_index(
        "ix_shipment_location_history_shipment_id",
        "shipment_location_history",
        ["shipment_id"],
    )
    op.create_index(
        "ix_shipment_location_history_recorded_at",
        "shipment_location_history",
        ["recorded_at"],
    )


def downgrade() -> None:
    op.drop_table("shipment_location_history")
    with op.batch_alter_table("shipments") as batch_op:
        batch_op.drop_index("ix_shipments_parent_shipment_id")
        batch_op.drop_index("ix_shipments_is_replacement")
        for col in [
            "partner_distributor_id",
            "backup_sourcing_request_id",
            "recovery_plan_id",
            "disruption_id",
            "parent_shipment_id",
            "is_replacement",
            "last_gps_at",
            "last_gps_lng",
            "last_gps_lat",
            "gps_tracking_active",
            "revised_eta",
            "is_coordinates_verified",
            "location_source",
            "destination_lng",
            "destination_lat",
            "origin_lng",
            "origin_lat",
        ]:
            batch_op.drop_column(col)
    with op.batch_alter_table("customer_orders") as batch_op:
        for col in [
            "delivery_location_source",
            "delivery_lng",
            "delivery_lat",
            "delivery_address",
        ]:
            batch_op.drop_column(col)
