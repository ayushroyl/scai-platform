"""phase4_distributor_statuses

Revision ID: a1b2c3d4e5f6
Revises: 9c4e1a2b3d50
Create Date: 2026-12-18 01:36:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "9c4e1a2b3d50"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("partner_distributors") as batch_op:
        batch_op.drop_constraint("ck_distributor_partnership_status", type_="check")
        batch_op.alter_column("partnership_status", type_=sa.String(24))
        batch_op.add_column(sa.Column("contact_person", sa.String(120), nullable=True))
        batch_op.add_column(sa.Column("city_region", sa.String(120), nullable=True))
        batch_op.add_column(sa.Column("service_coverage", sa.String(200), nullable=True))
        batch_op.add_column(
            sa.Column("avg_fulfilment_hours", sa.Float(), nullable=False, server_default="24.0")
        )
        batch_op.add_column(sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_check_constraint(
            "ck_distributor_partnership_status",
            "partnership_status IN ('PENDING_VERIFICATION','ACTIVE','PROBATION','INACTIVE','SUSPENDED','REJECTED')",
        )

    with op.batch_alter_table("distributor_product_inventories") as batch_op:
        batch_op.add_column(sa.Column("updated_by", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_dist_inv_updated_by", "users", ["updated_by"], ["id"])

    with op.batch_alter_table("backup_sourcing_requests") as batch_op:
        batch_op.drop_constraint("ck_backup_status", type_="check")
        batch_op.alter_column("status", type_=sa.String(28))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("approved_by", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key("fk_backup_approved_by", "users", ["approved_by"], ["id"])
        batch_op.create_check_constraint(
            "ck_backup_status",
            "status IN ('DRAFT','PENDING','PENDING_APPROVAL','APPROVED','SENT_TO_DISTRIBUTOR',"
            "'ACCEPTED','PARTIALLY_ACCEPTED','REJECTED','EXPIRED','CANCELLED','RESERVED',"
            "'FULFILMENT_IN_PROGRESS','FULFILLED','FAILED')",
        )


def downgrade() -> None:
    with op.batch_alter_table("backup_sourcing_requests") as batch_op:
        batch_op.drop_constraint("ck_backup_status", type_="check")
        batch_op.drop_constraint("fk_backup_approved_by", type_="foreignkey")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("approved_by")
        batch_op.drop_column("expires_at")
        batch_op.drop_column("notes")
        batch_op.alter_column("status", type_=sa.String(20))
        batch_op.create_check_constraint(
            "ck_backup_status",
            "status IN ('PENDING','ACCEPTED','REJECTED','RESERVED','FULFILLED','CANCELLED')",
        )

    with op.batch_alter_table("distributor_product_inventories") as batch_op:
        batch_op.drop_constraint("fk_dist_inv_updated_by", type_="foreignkey")
        batch_op.drop_column("updated_by")

    with op.batch_alter_table("partner_distributors") as batch_op:
        batch_op.drop_constraint("ck_distributor_partnership_status", type_="check")
        batch_op.drop_column("last_verified_at")
        batch_op.drop_column("avg_fulfilment_hours")
        batch_op.drop_column("service_coverage")
        batch_op.drop_column("city_region")
        batch_op.drop_column("contact_person")
        batch_op.alter_column("partnership_status", type_=sa.String(20))
        batch_op.create_check_constraint(
            "ck_distributor_partnership_status",
            "partnership_status IN ('ACTIVE','PROBATION','SUSPENDED')",
        )
