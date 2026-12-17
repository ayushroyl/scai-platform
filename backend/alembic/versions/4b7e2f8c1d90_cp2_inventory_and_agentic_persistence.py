"""CP2 inventory and agentic AI persistence schema

Revision ID: 4b7e2f8c1d90
Revises: 2a13af6792e8
Create Date: 2026-12-17 16:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4b7e2f8c1d90"
down_revision: Union[str, Sequence[str], None] = "2a13af6792e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("unit", sa.String(length=30), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_products_sku"), "products", ["sku"], unique=True)

    op.create_table(
        "warehouses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("location", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "inventory",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("warehouse_id", sa.Integer(), nullable=False),
        sa.Column("available_stock", sa.Integer(), nullable=False),
        sa.Column("safety_stock", sa.Integer(), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("available_stock >= 0", name="ck_available_stock"),
        sa.CheckConstraint("safety_stock >= 0", name="ck_safety_stock"),
        sa.CheckConstraint("lead_time_days > 0", name="ck_lead_time"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"]),
        sa.ForeignKeyConstraint(["warehouse_id"], ["warehouses.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("product_id", "warehouse_id", name="uq_product_warehouse"),
    )
    op.create_index(op.f("ix_inventory_product_id"), "inventory", ["product_id"], unique=False)
    op.create_index(op.f("ix_inventory_warehouse_id"), "inventory", ["warehouse_id"], unique=False)

    with op.batch_alter_table("shipments") as batch_op:
        batch_op.add_column(sa.Column("inventory_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("shipment_direction", sa.String(length=20), nullable=True))
        batch_op.create_foreign_key("fk_shipments_inventory_id", "inventory", ["inventory_id"], ["id"])
        batch_op.create_index(op.f("ix_shipments_inventory_id"), ["inventory_id"], unique=False)

    op.create_table(
        "inventory_transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("inventory_id", sa.Integer(), nullable=False),
        sa.Column("shipment_id", sa.Integer(), nullable=True),
        sa.Column("transaction_type", sa.String(length=10), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=250), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_transaction_quantity"),
        sa.CheckConstraint("transaction_type IN ('IN', 'OUT')", name="ck_transaction_type"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["inventory_id"], ["inventory.id"]),
        sa.ForeignKeyConstraint(["shipment_id"], ["shipments.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shipment_id", "transaction_type", name="uq_shipment_transaction"),
    )
    op.create_index(op.f("ix_inventory_transactions_created_at"), "inventory_transactions", ["created_at"], unique=False)
    op.create_index(op.f("ix_inventory_transactions_inventory_id"), "inventory_transactions", ["inventory_id"], unique=False)

    op.create_table(
        "supply_chain_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("severity_hint", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("disruption_status", sa.String(length=30), nullable=False),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_supply_chain_events_created_at"), "supply_chain_events", ["created_at"], unique=False)
    op.create_index(op.f("ix_supply_chain_events_disruption_status"), "supply_chain_events", ["disruption_status"], unique=False)
    op.create_index(op.f("ix_supply_chain_events_event_id"), "supply_chain_events", ["event_id"], unique=True)
    op.create_index(op.f("ix_supply_chain_events_event_type"), "supply_chain_events", ["event_type"], unique=False)
    op.create_index(op.f("ix_supply_chain_events_idempotency_key"), "supply_chain_events", ["idempotency_key"], unique=True)

    op.create_table(
        "agent_workflows",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workflow_id", sa.String(length=64), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("is_simulated_event", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("dispatched_agents_json", sa.Text(), nullable=False),
        sa.Column("conflicts_json", sa.Text(), nullable=False),
        sa.Column("impact_report_json", sa.Text(), nullable=True),
        sa.Column("recovery_plan_json", sa.Text(), nullable=True),
        sa.Column("audit_log_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["supply_chain_events.event_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_workflows_created_at"), "agent_workflows", ["created_at"], unique=False)
    op.create_index(op.f("ix_agent_workflows_event_id"), "agent_workflows", ["event_id"], unique=False)
    op.create_index(op.f("ix_agent_workflows_status"), "agent_workflows", ["status"], unique=False)
    op.create_index(op.f("ix_agent_workflows_workflow_id"), "agent_workflows", ["workflow_id"], unique=True)

    op.create_table(
        "agent_executions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workflow_id", sa.String(length=64), nullable=False),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("findings_json", sa.Text(), nullable=False),
        sa.Column("recommendations_json", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.Text(), nullable=False),
        sa.Column("data_quality_json", sa.Text(), nullable=False),
        sa.Column("execution_time_ms", sa.Float(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workflow_id"], ["agent_workflows.workflow_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_executions_agent_name"), "agent_executions", ["agent_name"], unique=False)
    op.create_index(op.f("ix_agent_executions_executed_at"), "agent_executions", ["executed_at"], unique=False)
    op.create_index(op.f("ix_agent_executions_status"), "agent_executions", ["status"], unique=False)
    op.create_index(op.f("ix_agent_executions_workflow_id"), "agent_executions", ["workflow_id"], unique=False)

    op.create_table(
        "recovery_recommendations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("workflow_id", sa.String(length=64), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("strategy_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("problem_description", sa.Text(), nullable=False),
        sa.Column("suggested_action", sa.Text(), nullable=False),
        sa.Column("expected_benefit", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("tradeoffs_json", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.Text(), nullable=False),
        sa.Column("simulated_execution_only", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('Pending', 'Approved', 'Rejected')", name="ck_recommendation_status"),
        sa.ForeignKeyConstraint(["event_id"], ["supply_chain_events.event_id"]),
        sa.ForeignKeyConstraint(["workflow_id"], ["agent_workflows.workflow_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_recovery_recommendations_created_at"), "recovery_recommendations", ["created_at"], unique=False)
    op.create_index(op.f("ix_recovery_recommendations_event_id"), "recovery_recommendations", ["event_id"], unique=False)
    op.create_index(op.f("ix_recovery_recommendations_status"), "recovery_recommendations", ["status"], unique=False)
    op.create_index(op.f("ix_recovery_recommendations_workflow_id"), "recovery_recommendations", ["workflow_id"], unique=False)

    op.create_table(
        "approval_decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recommendation_id", sa.String(length=64), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("decision_note", sa.Text(), nullable=False),
        sa.Column("decided_by_user_id", sa.Integer(), nullable=True),
        sa.Column("decided_by_username", sa.String(length=100), nullable=False),
        sa.Column("simulated_execution_only", sa.Boolean(), nullable=False),
        sa.Column("execution_outcome_json", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('Approved', 'Rejected')", name="ck_approval_decision"),
        sa.ForeignKeyConstraint(["decided_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["recommendation_id"], ["recovery_recommendations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_approval_decisions_decided_at"), "approval_decisions", ["decided_at"], unique=False)
    op.create_index(op.f("ix_approval_decisions_recommendation_id"), "approval_decisions", ["recommendation_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_approval_decisions_recommendation_id"), table_name="approval_decisions")
    op.drop_index(op.f("ix_approval_decisions_decided_at"), table_name="approval_decisions")
    op.drop_table("approval_decisions")
    op.drop_index(op.f("ix_recovery_recommendations_workflow_id"), table_name="recovery_recommendations")
    op.drop_index(op.f("ix_recovery_recommendations_status"), table_name="recovery_recommendations")
    op.drop_index(op.f("ix_recovery_recommendations_event_id"), table_name="recovery_recommendations")
    op.drop_index(op.f("ix_recovery_recommendations_created_at"), table_name="recovery_recommendations")
    op.drop_table("recovery_recommendations")
    op.drop_index(op.f("ix_agent_executions_workflow_id"), table_name="agent_executions")
    op.drop_index(op.f("ix_agent_executions_status"), table_name="agent_executions")
    op.drop_index(op.f("ix_agent_executions_executed_at"), table_name="agent_executions")
    op.drop_index(op.f("ix_agent_executions_agent_name"), table_name="agent_executions")
    op.drop_table("agent_executions")
    op.drop_index(op.f("ix_agent_workflows_workflow_id"), table_name="agent_workflows")
    op.drop_index(op.f("ix_agent_workflows_status"), table_name="agent_workflows")
    op.drop_index(op.f("ix_agent_workflows_event_id"), table_name="agent_workflows")
    op.drop_index(op.f("ix_agent_workflows_created_at"), table_name="agent_workflows")
    op.drop_table("agent_workflows")
    op.drop_index(op.f("ix_supply_chain_events_idempotency_key"), table_name="supply_chain_events")
    op.drop_index(op.f("ix_supply_chain_events_event_type"), table_name="supply_chain_events")
    op.drop_index(op.f("ix_supply_chain_events_event_id"), table_name="supply_chain_events")
    op.drop_index(op.f("ix_supply_chain_events_disruption_status"), table_name="supply_chain_events")
    op.drop_index(op.f("ix_supply_chain_events_created_at"), table_name="supply_chain_events")
    op.drop_table("supply_chain_events")
    op.drop_index(op.f("ix_inventory_transactions_inventory_id"), table_name="inventory_transactions")
    op.drop_index(op.f("ix_inventory_transactions_created_at"), table_name="inventory_transactions")
    op.drop_table("inventory_transactions")
    with op.batch_alter_table("shipments") as batch_op:
        batch_op.drop_index(op.f("ix_shipments_inventory_id"))
        batch_op.drop_constraint("fk_shipments_inventory_id", type_="foreignkey")
        batch_op.drop_column("shipment_direction")
        batch_op.drop_column("inventory_id")
    op.drop_index(op.f("ix_inventory_warehouse_id"), table_name="inventory")
    op.drop_index(op.f("ix_inventory_product_id"), table_name="inventory")
    op.drop_table("inventory")
    op.drop_table("warehouses")
    op.drop_index(op.f("ix_products_sku"), table_name="products")
    op.drop_table("products")
