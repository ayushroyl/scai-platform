"""phase2_orders_distributors_reconciliation

Revision ID: 9c4e1a2b3d50
Revises: 4b7e2f8c1d90
Create Date: 2026-12-18 01:05:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c4e1a2b3d50"
down_revision: Union[str, Sequence[str], None] = "4b7e2f8c1d90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Extend existing users table role check
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")
        batch_op.create_check_constraint(
            "ck_users_role",
            "role IN ('admin','operator','distributor','customer','viewer')",
        )

    # 2. Extend products table
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(
            sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False, server_default="0.00")
        )
        batch_op.add_column(
            sa.Column("holding_rate", sa.Numeric(6, 4), nullable=False, server_default="0.2000")
        )
        batch_op.add_column(
            sa.Column("ordering_cost", sa.Numeric(12, 2), nullable=False, server_default="50.00")
        )
        batch_op.add_column(sa.Column("abc_class", sa.String(1), nullable=True))
        batch_op.add_column(sa.Column("xyz_class", sa.String(1), nullable=True))
        batch_op.create_check_constraint("ck_product_unit_cost", "unit_cost >= 0")
        batch_op.create_check_constraint("ck_product_holding_rate", "holding_rate >= 0")
        batch_op.create_check_constraint("ck_product_ordering_cost", "ordering_cost >= 0")

    # 3. Extend warehouses table
    with op.batch_alter_table("warehouses") as batch_op:
        batch_op.add_column(sa.Column("latitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("longitude", sa.Float(), nullable=True))

    # 4. Extend inventory table and preserve existing available_stock as on_hand_qty
    with op.batch_alter_table("inventory") as batch_op:
        batch_op.add_column(sa.Column("on_hand_qty", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("reserved_qty", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("damaged_qty", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("incoming_qty", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("reorder_point", sa.Integer(), nullable=False, server_default="50"))
        batch_op.add_column(sa.Column("eoq", sa.Integer(), nullable=False, server_default="100"))

    op.execute("UPDATE inventory SET on_hand_qty = available_stock")

    with op.batch_alter_table("inventory") as batch_op:
        batch_op.create_check_constraint("ck_inventory_on_hand", "on_hand_qty >= 0")
        batch_op.create_check_constraint("ck_inventory_reserved", "reserved_qty >= 0")
        batch_op.create_check_constraint("ck_inventory_damaged", "damaged_qty >= 0")
        batch_op.create_check_constraint("ck_inventory_incoming", "incoming_qty >= 0")
        batch_op.create_check_constraint(
            "ck_inventory_allocation_bounds",
            "reserved_qty + damaged_qty <= on_hand_qty",
        )

    # 5. Customer Orders, Items, Reservations & Purchase Orders
    op.create_table(
        "customer_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_number", sa.String(64), nullable=False),
        sa.Column("customer_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("customer_ref", sa.String(64), nullable=False),
        sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id"), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="PENDING"),
        sa.Column("cancellation_state", sa.String(30), nullable=False, server_default="NONE"),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("original_eta", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_eta", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING','CONFIRMED','PARTIALLY_ALLOCATED','FULLY_ALLOCATED',"
            "'BACKORDERED','CANCELLED','DISPATCHED','DELIVERED')",
            name="ck_customer_order_status",
        ),
        sa.CheckConstraint(
            "cancellation_state IN ('NONE','CANCELLATION_THREAT','CANCELLATION_RISK',"
            "'CANCELLATION_REQUEST','CONFIRMED_CANCELLATION')",
            name="ck_customer_order_cancellation_state",
        ),
        sa.CheckConstraint("total_amount >= 0", name="ck_customer_order_total_amount"),
    )
    op.create_index("ix_customer_orders_order_number", "customer_orders", ["order_number"], unique=True)
    op.create_index("ix_customer_orders_customer_user_id", "customer_orders", ["customer_user_id"])
    op.create_index("ix_customer_orders_customer_ref", "customer_orders", ["customer_ref"])
    op.create_index("ix_customer_orders_warehouse_id", "customer_orders", ["warehouse_id"])
    op.create_index("ix_customer_orders_status", "customer_orders", ["status"])
    op.create_index("ix_customer_orders_cancellation_state", "customer_orders", ["cancellation_state"])
    op.create_index("ix_customer_orders_created_at", "customer_orders", ["created_at"])

    op.create_table(
        "customer_order_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey("customer_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("ordered_qty", sa.Integer(), nullable=False),
        sa.Column("allocated_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shortage_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("order_id", "product_id", name="uq_order_product"),
        sa.CheckConstraint("ordered_qty > 0", name="ck_order_item_ordered_qty"),
        sa.CheckConstraint("allocated_qty >= 0", name="ck_order_item_allocated_qty"),
        sa.CheckConstraint("shortage_qty >= 0", name="ck_order_item_shortage_qty"),
        sa.CheckConstraint("allocated_qty + shortage_qty = ordered_qty", name="ck_order_item_balance"),
        sa.CheckConstraint("unit_price >= 0", name="ck_order_item_unit_price"),
    )
    op.create_index("ix_customer_order_items_order_id", "customer_order_items", ["order_id"])
    op.create_index("ix_customer_order_items_product_id", "customer_order_items", ["product_id"])

    op.create_table(
        "inventory_reservations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reservation_code", sa.String(64), nullable=False),
        sa.Column("inventory_id", sa.Integer(), sa.ForeignKey("inventory.id"), nullable=False),
        sa.Column(
            "order_item_id",
            sa.Integer(),
            sa.ForeignKey("customer_order_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reserved_qty", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("reserved_qty > 0", name="ck_inv_reservation_qty"),
        sa.CheckConstraint(
            "status IN ('ACTIVE','RELEASED','FULFILLED','CANCELLED')",
            name="ck_inv_reservation_status",
        ),
    )
    op.create_index("ix_inventory_reservations_reservation_code", "inventory_reservations", ["reservation_code"], unique=True)
    op.create_index("ix_inventory_reservations_inventory_id", "inventory_reservations", ["inventory_id"])
    op.create_index("ix_inventory_reservations_order_item_id", "inventory_reservations", ["order_item_id"])
    op.create_index("ix_inventory_reservations_status", "inventory_reservations", ["status"])
    op.create_index("ix_inventory_reservations_idempotency_key", "inventory_reservations", ["idempotency_key"], unique=True)
    op.create_index("ix_inventory_reservations_created_at", "inventory_reservations", ["created_at"])

    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("po_number", sa.String(64), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id"), nullable=False),
        sa.Column("supplier_ref", sa.String(80), nullable=False),
        sa.Column("ordered_qty", sa.Integer(), nullable=False),
        sa.Column("received_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("expected_arrival", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("ordered_qty > 0", name="ck_po_ordered_qty"),
        sa.CheckConstraint("received_qty >= 0", name="ck_po_received_qty"),
        sa.CheckConstraint("received_qty <= ordered_qty", name="ck_po_received_bounds"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_po_unit_cost"),
        sa.CheckConstraint(
            "status IN ('DRAFT','APPROVED','ORDERED','PARTIALLY_RECEIVED','RECEIVED','CANCELLED')",
            name="ck_po_status",
        ),
    )
    op.create_index("ix_purchase_orders_po_number", "purchase_orders", ["po_number"], unique=True)
    op.create_index("ix_purchase_orders_product_id", "purchase_orders", ["product_id"])
    op.create_index("ix_purchase_orders_warehouse_id", "purchase_orders", ["warehouse_id"])
    op.create_index("ix_purchase_orders_status", "purchase_orders", ["status"])
    op.create_index("ix_purchase_orders_expected_arrival", "purchase_orders", ["expected_arrival"])
    op.create_index("ix_purchase_orders_created_at", "purchase_orders", ["created_at"])

    # 6. Extend shipments with optional order/warehouse/carrier/loaded_qty/distance
    with op.batch_alter_table("shipments") as batch_op:
        batch_op.add_column(sa.Column("order_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("origin_warehouse_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("carrier_id", sa.String(50), nullable=True))
        batch_op.add_column(sa.Column("loaded_qty", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("route_distance_km", sa.Float(), nullable=True))
        batch_op.create_foreign_key("fk_shipments_order_id", "customer_orders", ["order_id"], ["id"])
        batch_op.create_foreign_key("fk_shipments_origin_wh", "warehouses", ["origin_warehouse_id"], ["id"])
        batch_op.create_index("ix_shipments_order_id", ["order_id"])
        batch_op.create_index("ix_shipments_origin_warehouse_id", ["origin_warehouse_id"])

    # 7. Partner Distributors, Distributor Inventory & Backup Sourcing Requests
    op.create_table(
        "partner_distributors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("distributor_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("location", sa.String(200), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("contact_email", sa.String(150), nullable=True),
        sa.Column("contact_phone", sa.String(40), nullable=True),
        sa.Column("partnership_status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("reliability_score", sa.Float(), nullable=False, server_default="0.9"),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "partnership_status IN ('ACTIVE','PROBATION','SUSPENDED')",
            name="ck_distributor_partnership_status",
        ),
        sa.CheckConstraint(
            "reliability_score >= 0 AND reliability_score <= 1",
            name="ck_distributor_reliability_score",
        ),
    )
    op.create_index("ix_partner_distributors_distributor_code", "partner_distributors", ["distributor_code"], unique=True)
    op.create_index("ix_partner_distributors_owner_user_id", "partner_distributors", ["owner_user_id"])
    op.create_index("ix_partner_distributors_partnership_status", "partner_distributors", ["partnership_status"])

    op.create_table(
        "distributor_product_inventories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "distributor_id",
            sa.Integer(),
            sa.ForeignKey("partner_distributors.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("physical_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reserved_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("damaged_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("daily_capacity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("emergency_capacity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("lead_time_days", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("distributor_id", "product_id", name="uq_distributor_product"),
        sa.CheckConstraint("physical_stock >= 0", name="ck_dist_physical_stock"),
        sa.CheckConstraint("reserved_stock >= 0", name="ck_dist_reserved_stock"),
        sa.CheckConstraint("damaged_stock >= 0", name="ck_dist_damaged_stock"),
        sa.CheckConstraint("available_stock >= 0", name="ck_dist_available_stock"),
        sa.CheckConstraint("reserved_stock + damaged_stock <= physical_stock", name="ck_dist_stock_bounds"),
        sa.CheckConstraint("daily_capacity >= 0", name="ck_dist_daily_capacity"),
        sa.CheckConstraint("emergency_capacity >= 0", name="ck_dist_emergency_capacity"),
        sa.CheckConstraint("unit_price >= 0", name="ck_dist_unit_price"),
        sa.CheckConstraint("lead_time_days > 0", name="ck_dist_lead_time_days"),
    )
    op.create_index("ix_distributor_product_inventories_distributor_id", "distributor_product_inventories", ["distributor_id"])
    op.create_index("ix_distributor_product_inventories_product_id", "distributor_product_inventories", ["product_id"])
    op.create_index("ix_distributor_product_inventories_last_verified_at", "distributor_product_inventories", ["last_verified_at"])

    op.create_table(
        "backup_sourcing_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_code", sa.String(64), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("customer_orders.id"), nullable=True),
        sa.Column(
            "distributor_inventory_id",
            sa.Integer(),
            sa.ForeignKey("distributor_product_inventories.id"),
            nullable=False,
        ),
        sa.Column(
            "recommendation_id",
            sa.String(64),
            sa.ForeignKey("recovery_recommendations.id"),
            nullable=True,
        ),
        sa.Column("requested_qty", sa.Integer(), nullable=False),
        sa.Column("allocated_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quoted_unit_price", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("estimated_delivery", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("responded_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("requested_qty > 0", name="ck_backup_req_qty"),
        sa.CheckConstraint("allocated_qty >= 0", name="ck_backup_alloc_qty"),
        sa.CheckConstraint("allocated_qty <= requested_qty", name="ck_backup_alloc_bounds"),
        sa.CheckConstraint("quoted_unit_price >= 0", name="ck_backup_unit_price"),
        sa.CheckConstraint(
            "status IN ('PENDING','ACCEPTED','REJECTED','RESERVED','FULFILLED','CANCELLED')",
            name="ck_backup_status",
        ),
    )
    op.create_index("ix_backup_sourcing_requests_request_code", "backup_sourcing_requests", ["request_code"], unique=True)
    op.create_index("ix_backup_sourcing_requests_order_id", "backup_sourcing_requests", ["order_id"])
    op.create_index("ix_backup_sourcing_requests_distributor_inventory_id", "backup_sourcing_requests", ["distributor_inventory_id"])
    op.create_index("ix_backup_sourcing_requests_recommendation_id", "backup_sourcing_requests", ["recommendation_id"])
    op.create_index("ix_backup_sourcing_requests_status", "backup_sourcing_requests", ["status"])
    op.create_index("ix_backup_sourcing_requests_idempotency_key", "backup_sourcing_requests", ["idempotency_key"], unique=True)
    op.create_index("ix_backup_sourcing_requests_created_at", "backup_sourcing_requests", ["created_at"])

    # 8. Shipment Manifests, Receipts & Reconciliations
    op.create_table(
        "shipment_manifests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("manifest_number", sa.String(64), nullable=False),
        sa.Column(
            "shipment_id",
            sa.Integer(),
            sa.ForeignKey("shipments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("loaded_qty", sa.Integer(), nullable=False),
        sa.Column("dispatched_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("loaded_qty > 0", name="ck_manifest_loaded_qty"),
    )
    op.create_index("ix_shipment_manifests_manifest_number", "shipment_manifests", ["manifest_number"], unique=True)
    op.create_index("ix_shipment_manifests_shipment_id", "shipment_manifests", ["shipment_id"], unique=True)

    op.create_table(
        "shipment_receipts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("receipt_number", sa.String(64), nullable=False),
        sa.Column(
            "manifest_id",
            sa.Integer(),
            sa.ForeignKey("shipment_manifests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("receipt_sequence", sa.Integer(), nullable=False),
        sa.Column("good_received_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("damaged_received_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("received_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evidence_reference", sa.String(255), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.UniqueConstraint("manifest_id", "receipt_sequence", name="uq_manifest_receipt_seq"),
        sa.CheckConstraint("receipt_sequence > 0", name="ck_receipt_sequence"),
        sa.CheckConstraint("good_received_qty >= 0", name="ck_receipt_good_qty"),
        sa.CheckConstraint("damaged_received_qty >= 0", name="ck_receipt_damaged_qty"),
    )
    op.create_index("ix_shipment_receipts_receipt_number", "shipment_receipts", ["receipt_number"], unique=True)
    op.create_index("ix_shipment_receipts_manifest_id", "shipment_receipts", ["manifest_id"])
    op.create_index("ix_shipment_receipts_received_at", "shipment_receipts", ["received_at"])
    op.create_index("ix_shipment_receipts_idempotency_key", "shipment_receipts", ["idempotency_key"], unique=True)

    op.create_table(
        "shipment_reconciliations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "shipment_id",
            sa.Integer(),
            sa.ForeignKey("shipments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "manifest_id",
            sa.Integer(),
            sa.ForeignKey("shipment_manifests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("loaded_qty", sa.Integer(), nullable=False),
        sa.Column("total_good_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_damaged_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("remaining_qty", sa.Integer(), nullable=False),
        sa.Column("missing_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("investigation_status", sa.String(30), nullable=False, server_default="PARTIAL_RECEIPT_OPEN"),
        sa.Column("discrepancy_reason", sa.Text(), nullable=True),
        sa.Column("evidence_reference", sa.String(255), nullable=True),
        sa.Column("audited_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("loaded_qty > 0", name="ck_recon_loaded_qty"),
        sa.CheckConstraint("total_good_received >= 0", name="ck_recon_good_qty"),
        sa.CheckConstraint("total_damaged_received >= 0", name="ck_recon_damaged_qty"),
        sa.CheckConstraint("remaining_qty >= 0", name="ck_recon_remaining_qty"),
        sa.CheckConstraint("missing_qty >= 0", name="ck_recon_missing_qty"),
        sa.CheckConstraint(
            "total_good_received + total_damaged_received + remaining_qty + missing_qty = loaded_qty",
            name="ck_recon_balance",
        ),
        sa.CheckConstraint(
            "investigation_status IN ('NONE','PARTIAL_RECEIPT_OPEN','UNDER_INVESTIGATION','RESOLVED')",
            name="ck_recon_investigation_status",
        ),
    )
    op.create_index("ix_shipment_reconciliations_shipment_id", "shipment_reconciliations", ["shipment_id"], unique=True)
    op.create_index("ix_shipment_reconciliations_manifest_id", "shipment_reconciliations", ["manifest_id"], unique=True)
    op.create_index("ix_shipment_reconciliations_investigation_status", "shipment_reconciliations", ["investigation_status"])

    # 9. Disruption Events
    op.create_table(
        "disruption_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("disruption_code", sa.String(64), nullable=False),
        sa.Column("shipment_id", sa.Integer(), sa.ForeignKey("shipments.id"), nullable=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("customer_orders.id"), nullable=True),
        sa.Column(
            "supply_chain_event_id",
            sa.String(64),
            sa.ForeignKey("supply_chain_events.event_id"),
            nullable=True,
        ),
        sa.Column("disruption_type", sa.String(64), nullable=False),
        sa.Column("verification_status", sa.String(20), nullable=False, server_default="REPORTED"),
        sa.Column("severity_level", sa.String(20), nullable=False, server_default="MEDIUM"),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("reported_affected_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("confirmed_damage_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("confirmed_missing_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence_reference", sa.String(255), nullable=True),
        sa.Column("recovery_status", sa.String(24), nullable=False, server_default="NONE"),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reported_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "verification_status IN ('REPORTED','SUSPECTED','CONFIRMED')",
            name="ck_disruption_verification_status",
        ),
        sa.CheckConstraint(
            "severity_level IN ('LOW','MEDIUM','HIGH','CRITICAL')",
            name="ck_disruption_severity",
        ),
        sa.CheckConstraint(
            "recovery_status IN ('NONE','PENDING_APPROVAL','IN_PROGRESS','RESOLVED')",
            name="ck_disruption_recovery_status",
        ),
        sa.CheckConstraint("reported_affected_qty >= 0", name="ck_disruption_rep_qty"),
        sa.CheckConstraint("confirmed_damage_qty >= 0", name="ck_disruption_dmg_qty"),
        sa.CheckConstraint("confirmed_missing_qty >= 0", name="ck_disruption_miss_qty"),
        sa.CheckConstraint(
            "verification_status = 'CONFIRMED' OR (confirmed_damage_qty = 0 AND confirmed_missing_qty = 0)",
            name="ck_disruption_unconfirmed_no_loss",
        ),
    )
    op.create_index("ix_disruption_events_disruption_code", "disruption_events", ["disruption_code"], unique=True)
    op.create_index("ix_disruption_events_shipment_id", "disruption_events", ["shipment_id"])
    op.create_index("ix_disruption_events_order_id", "disruption_events", ["order_id"])
    op.create_index("ix_disruption_events_supply_chain_event_id", "disruption_events", ["supply_chain_event_id"])
    op.create_index("ix_disruption_events_disruption_type", "disruption_events", ["disruption_type"])
    op.create_index("ix_disruption_events_verification_status", "disruption_events", ["verification_status"])
    op.create_index("ix_disruption_events_severity_level", "disruption_events", ["severity_level"])
    op.create_index("ix_disruption_events_recovery_status", "disruption_events", ["recovery_status"])
    op.create_index("ix_disruption_events_occurred_at", "disruption_events", ["occurred_at"])

    # 10. Customer Notifications
    op.create_table(
        "customer_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "recipient_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("recipient_role", sa.String(20), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("customer_orders.id"), nullable=True),
        sa.Column("shipment_id", sa.Integer(), sa.ForeignKey("shipments.id"), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_customer_notifications_recipient_user_id", "customer_notifications", ["recipient_user_id"])
    op.create_index("ix_customer_notifications_recipient_role", "customer_notifications", ["recipient_role"])
    op.create_index("ix_customer_notifications_category", "customer_notifications", ["category"])
    op.create_index("ix_customer_notifications_order_id", "customer_notifications", ["order_id"])
    op.create_index("ix_customer_notifications_shipment_id", "customer_notifications", ["shipment_id"])
    op.create_index("ix_customer_notifications_is_read", "customer_notifications", ["is_read"])
    op.create_index("ix_customer_notifications_created_at", "customer_notifications", ["created_at"])


def downgrade() -> None:
    op.drop_table("customer_notifications")
    op.drop_table("disruption_events")
    op.drop_table("shipment_reconciliations")
    op.drop_table("shipment_receipts")
    op.drop_table("shipment_manifests")
    op.drop_table("backup_sourcing_requests")
    op.drop_table("distributor_product_inventories")
    op.drop_table("partner_distributors")

    with op.batch_alter_table("shipments") as batch_op:
        batch_op.drop_index("ix_shipments_origin_warehouse_id")
        batch_op.drop_index("ix_shipments_order_id")
        batch_op.drop_constraint("fk_shipments_origin_wh", type_="foreignkey")
        batch_op.drop_constraint("fk_shipments_order_id", type_="foreignkey")
        batch_op.drop_column("route_distance_km")
        batch_op.drop_column("loaded_qty")
        batch_op.drop_column("carrier_id")
        batch_op.drop_column("origin_warehouse_id")
        batch_op.drop_column("order_id")

    op.drop_table("purchase_orders")
    op.drop_table("inventory_reservations")
    op.drop_table("customer_order_items")
    op.drop_table("customer_orders")

    with op.batch_alter_table("inventory") as batch_op:
        batch_op.drop_constraint("ck_inventory_allocation_bounds", type_="check")
        batch_op.drop_constraint("ck_inventory_incoming", type_="check")
        batch_op.drop_constraint("ck_inventory_damaged", type_="check")
        batch_op.drop_constraint("ck_inventory_reserved", type_="check")
        batch_op.drop_constraint("ck_inventory_on_hand", type_="check")
        batch_op.drop_column("eoq")
        batch_op.drop_column("reorder_point")
        batch_op.drop_column("incoming_qty")
        batch_op.drop_column("damaged_qty")
        batch_op.drop_column("reserved_qty")
        batch_op.drop_column("on_hand_qty")

    with op.batch_alter_table("warehouses") as batch_op:
        batch_op.drop_column("longitude")
        batch_op.drop_column("latitude")

    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_constraint("ck_product_ordering_cost", type_="check")
        batch_op.drop_constraint("ck_product_holding_rate", type_="check")
        batch_op.drop_constraint("ck_product_unit_cost", type_="check")
        batch_op.drop_column("xyz_class")
        batch_op.drop_column("abc_class")
        batch_op.drop_column("ordering_cost")
        batch_op.drop_column("holding_rate")
        batch_op.drop_column("unit_cost")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")
        batch_op.create_check_constraint(
            "ck_users_role",
            "role IN ('admin','operator','viewer')",
        )
