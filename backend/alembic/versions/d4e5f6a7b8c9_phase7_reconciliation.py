"""phase7_reconciliation

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-18 02:13:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("shipment_manifests") as batch_op:
        batch_op.add_column(sa.Column("order_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("product_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("warehouse_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("distributor_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("purchase_order_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("expected_qty", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("unit", sa.String(30), nullable=False, server_default="units"))
        batch_op.add_column(sa.Column("batch_lot_number", sa.String(80), nullable=True))
        batch_op.add_column(sa.Column("dispatch_location", sa.String(200), nullable=True))
        batch_op.add_column(sa.Column("carrier_ref", sa.String(100), nullable=True))
        batch_op.add_column(sa.Column("verification_status", sa.String(24), nullable=False, server_default="FINALIZED"))
        batch_op.add_column(sa.Column("is_finalized", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column("evidence_reference", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("idempotency_key", sa.String(128), nullable=True))
        batch_op.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key("fk_man_order", "customer_orders", ["order_id"], ["id"])
        batch_op.create_foreign_key("fk_man_prod", "products", ["product_id"], ["id"])
        batch_op.create_foreign_key("fk_man_wh", "warehouses", ["warehouse_id"], ["id"])
        batch_op.create_foreign_key("fk_man_dist", "partner_distributors", ["distributor_id"], ["id"])
        batch_op.create_foreign_key("fk_man_po", "purchase_orders", ["purchase_order_id"], ["id"])
        batch_op.create_index("ix_shipment_manifests_idempotency_key", ["idempotency_key"], unique=True)

    op.create_table(
        "shipment_manifest_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "manifest_id",
            sa.Integer(),
            sa.ForeignKey("shipment_manifests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("expected_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("loaded_qty", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(30), nullable=False, server_default="units"),
        sa.Column("batch_lot_number", sa.String(80), nullable=True),
        sa.UniqueConstraint("manifest_id", "product_id", name="uq_manifest_product_line"),
        sa.CheckConstraint("loaded_qty > 0", name="ck_manifest_line_loaded"),
        sa.CheckConstraint("expected_qty >= 0", name="ck_manifest_line_expected"),
    )
    op.create_index("ix_man_line_manifest", "shipment_manifest_lines", ["manifest_id"])
    op.create_index("ix_man_line_product", "shipment_manifest_lines", ["product_id"])

    with op.batch_alter_table("shipment_receipts") as batch_op:
        batch_op.add_column(sa.Column("shipment_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("product_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("receiving_warehouse_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("rejected_qty", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("batch_lot_number", sa.String(80), nullable=True))
        batch_op.add_column(sa.Column("verification_status", sa.String(24), nullable=False, server_default="VERIFIED"))
        batch_op.add_column(sa.Column("reversed_receipt_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_rcpt_ship", "shipments", ["shipment_id"], ["id"])
        batch_op.create_foreign_key("fk_rcpt_prod", "products", ["product_id"], ["id"])
        batch_op.create_foreign_key("fk_rcpt_wh", "warehouses", ["receiving_warehouse_id"], ["id"])
        batch_op.create_foreign_key("fk_rcpt_rev", "shipment_receipts", ["reversed_receipt_id"], ["id"])
        batch_op.create_check_constraint("ck_receipt_rejected_qty", "rejected_qty >= 0")

    with op.batch_alter_table("shipment_reconciliations") as batch_op:
        batch_op.drop_constraint("ck_recon_investigation_status", type_="check")
        batch_op.add_column(sa.Column("discrepancy_type", sa.String(64), nullable=True))
        batch_op.add_column(sa.Column("severity_level", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("investigation_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("root_cause", sa.String(100), nullable=True))
        batch_op.add_column(sa.Column("disruption_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("assigned_operator_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_recon_disr", "disruption_events", ["disruption_id"], ["id"])
        batch_op.create_foreign_key("fk_recon_assign", "users", ["assigned_operator_id"], ["id"])
        batch_op.create_check_constraint(
            "ck_recon_investigation_status",
            "investigation_status IN ('NONE','DRAFT','DISPATCHED','IN_TRANSIT',"
            "'PARTIAL_RECEIPT_OPEN','PARTIALLY_RECEIVED','FULLY_RECEIVED',"
            "'DISCREPANCY_DETECTED','UNDER_INVESTIGATION','RESOLVED','CLOSED','CANCELLED')",
        )


def downgrade() -> None:
    with op.batch_alter_table("shipment_reconciliations") as batch_op:
        batch_op.drop_constraint("ck_recon_investigation_status", type_="check")
        batch_op.drop_constraint("fk_recon_assign", type_="foreignkey")
        batch_op.drop_constraint("fk_recon_disr", type_="foreignkey")
        batch_op.drop_column("assigned_operator_id")
        batch_op.drop_column("disruption_id")
        batch_op.drop_column("root_cause")
        batch_op.drop_column("investigation_notes")
        batch_op.drop_column("severity_level")
        batch_op.drop_column("discrepancy_type")
        batch_op.create_check_constraint(
            "ck_recon_investigation_status",
            "investigation_status IN ('NONE','PARTIAL_RECEIPT_OPEN','UNDER_INVESTIGATION','RESOLVED')",
        )

    with op.batch_alter_table("shipment_receipts") as batch_op:
        batch_op.drop_constraint("ck_receipt_rejected_qty", type_="check")
        batch_op.drop_constraint("fk_rcpt_rev", type_="foreignkey")
        batch_op.drop_constraint("fk_rcpt_wh", type_="foreignkey")
        batch_op.drop_constraint("fk_rcpt_prod", type_="foreignkey")
        batch_op.drop_constraint("fk_rcpt_ship", type_="foreignkey")
        batch_op.drop_column("reversed_receipt_id")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("batch_lot_number")
        batch_op.drop_column("rejected_qty")
        batch_op.drop_column("receiving_warehouse_id")
        batch_op.drop_column("product_id")
        batch_op.drop_column("shipment_id")

    op.drop_table("shipment_manifest_lines")

    with op.batch_alter_table("shipment_manifests") as batch_op:
        batch_op.drop_index("ix_shipment_manifests_idempotency_key")
        batch_op.drop_constraint("fk_man_po", type_="foreignkey")
        batch_op.drop_constraint("fk_man_dist", type_="foreignkey")
        batch_op.drop_constraint("fk_man_wh", type_="foreignkey")
        batch_op.drop_constraint("fk_man_prod", type_="foreignkey")
        batch_op.drop_constraint("fk_man_order", type_="foreignkey")
        batch_op.drop_column("updated_at")
        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("evidence_reference")
        batch_op.drop_column("is_finalized")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("carrier_ref")
        batch_op.drop_column("dispatch_location")
        batch_op.drop_column("batch_lot_number")
        batch_op.drop_column("unit")
        batch_op.drop_column("expected_qty")
        batch_op.drop_column("purchase_order_id")
        batch_op.drop_column("distributor_id")
        batch_op.drop_column("warehouse_id")
        batch_op.drop_column("product_id")
        batch_op.drop_column("order_id")
