"""notification delivery (Phase 7): attempts, retry time, claim, last error, channels, read; push subscriptions"""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("notification") as b:
        b.add_column(sa.Column("attempts", sa.Integer(), server_default="0", nullable=False))
        b.add_column(sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("last_error", sa.String(length=300), nullable=True))
        b.add_column(sa.Column("delivered_via", sa.String(length=100), nullable=True))
        b.add_column(sa.Column("read_at", sa.DateTime(timezone=True), nullable=True))
        b.create_index("ix_notification_due", ["status", "scheduled_for"])
    op.create_table(
        "push_subscription",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("endpoint", sa.String(length=500), nullable=False),
        sa.Column("p256dh", sa.String(length=200), nullable=False),
        sa.Column("auth", sa.String(length=100), nullable=False),
        sa.Column("user_agent", sa.String(length=200), nullable=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("endpoint"),
    )
    op.create_index("ix_push_subscription_user_id", "push_subscription", ["user_id"])
    op.create_index("ix_push_subscription_institution_id", "push_subscription", ["institution_id"])


def downgrade() -> None:
    op.drop_index("ix_push_subscription_institution_id", table_name="push_subscription")
    op.drop_index("ix_push_subscription_user_id", table_name="push_subscription")
    op.drop_table("push_subscription")
    with op.batch_alter_table("notification") as b:
        b.drop_index("ix_notification_due")
        for c in (
            "read_at",
            "delivered_via",
            "last_error",
            "claimed_at",
            "next_attempt_at",
            "attempts",
        ):
            b.drop_column(c)
