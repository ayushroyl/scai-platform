"""Phase 8: Extend customer_notifications and add notification_preferences.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-18 02:35:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customer_notifications") as batch_op:
        batch_op.add_column(sa.Column("event_id", sa.String(100), nullable=True))
        batch_op.add_column(
            sa.Column(
                "event_type",
                sa.String(80),
                nullable=False,
                server_default="SYSTEM_NOTICE",
            )
        )
        batch_op.add_column(
            sa.Column(
                "priority", sa.String(20), nullable=False, server_default="NORMAL"
            )
        )
        batch_op.add_column(sa.Column("disruption_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("distributor_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_notif_disruption_id",
            "disruption_events",
            ["disruption_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_notif_distributor_id",
            "partner_distributors",
            ["distributor_id"],
            ["id"],
        )
        batch_op.add_column(sa.Column("related_entity_type", sa.String(50), nullable=True))
        batch_op.add_column(sa.Column("related_entity_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("action_url", sa.String(255), nullable=True))
        batch_op.add_column(
            sa.Column("channel", sa.String(20), nullable=False, server_default="IN_APP")
        )
        batch_op.add_column(
            sa.Column(
                "delivery_status",
                sa.String(24),
                nullable=False,
                server_default="PENDING",
            )
        )
        batch_op.add_column(
            sa.Column(
                "delivery_attempts", sa.Integer(), nullable=False, server_default="0"
            )
        )
        batch_op.add_column(sa.Column("last_delivery_error", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "external_status",
                sa.String(24),
                nullable=False,
                server_default="NOT_CONFIGURED",
            )
        )
        batch_op.add_column(sa.Column("idempotency_key", sa.String(160), nullable=True))
        batch_op.add_column(sa.Column("read_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            )
        )
        batch_op.create_index("ix_customer_notifications_event_id", ["event_id"])
        batch_op.create_index("ix_customer_notifications_event_type", ["event_type"])
        batch_op.create_index("ix_customer_notifications_priority", ["priority"])
        batch_op.create_index("ix_customer_notifications_delivery_status", ["delivery_status"])
        batch_op.create_index(
            "ix_customer_notifications_idempotency_key",
            ["idempotency_key"],
            unique=True,
        )
        batch_op.create_index(
            "ix_notif_recipient_read_created",
            ["recipient_user_id", "is_read", "created_at"],
        )

    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("in_app_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("websocket_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sms_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("email_address", sa.String(255), nullable=True),
        sa.Column("phone_number", sa.String(40), nullable=True),
        sa.Column(
            "enabled_categories",
            sa.Text(),
            nullable=False,
            server_default='["ORDER","INVENTORY","SHIPMENT","DISRUPTION","RECONCILIATION","RECOVERY","REPLENISHMENT","DISTRIBUTOR","SYSTEM"]',
        ),
        sa.Column("min_priority", sa.String(20), nullable=False, server_default="LOW"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_notification_preferences_user_id",
        "notification_preferences",
        ["user_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_notification_preferences_user_id", table_name="notification_preferences")
    op.drop_table("notification_preferences")
    with op.batch_alter_table("customer_notifications") as batch_op:
        batch_op.drop_index("ix_notif_recipient_read_created")
        batch_op.drop_index("ix_customer_notifications_idempotency_key")
        batch_op.drop_index("ix_customer_notifications_delivery_status")
        batch_op.drop_index("ix_customer_notifications_priority")
        batch_op.drop_index("ix_customer_notifications_event_type")
        batch_op.drop_index("ix_customer_notifications_event_id")
        for col in [
            "updated_at",
            "read_at",
            "idempotency_key",
            "external_status",
            "last_delivery_error",
            "delivery_attempts",
            "delivery_status",
            "channel",
            "action_url",
            "related_entity_id",
            "related_entity_type",
            "distributor_id",
            "disruption_id",
            "priority",
            "event_type",
            "event_id",
        ]:
            batch_op.drop_column(col)
