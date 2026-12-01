"""duty exchange (Phase 6): open-request guard, reason, duty snapshot, peer/principal timestamps; duty_id nullable"""

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("duty_exchange") as b:
        b.alter_column("duty_id", existing_type=sa.Integer(), nullable=True)
        b.add_column(sa.Column("open_key", sa.String(length=40), nullable=True))
        b.add_column(sa.Column("reason", sa.String(length=300), nullable=True))
        b.add_column(sa.Column("duty_date", sa.Date(), nullable=True))
        b.add_column(sa.Column("duty_shift", sa.String(length=10), nullable=True))
        b.add_column(sa.Column("duty_type", sa.String(length=12), nullable=True))
        b.add_column(sa.Column("duty_label", sa.String(length=120), nullable=True))
        b.add_column(sa.Column("peer_responded_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("decided_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("decision_note", sa.String(length=300), nullable=True))
        b.create_unique_constraint("uq_duty_exchange_open_key", ["open_key"])
        b.create_foreign_key("fk_duty_exchange_decided_by", "user_account", ["decided_by"], ["id"])
        b.create_index("ix_duty_exchange_requester_id", ["requester_id"])
        b.create_index("ix_duty_exchange_peer_id", ["peer_id"])


def downgrade() -> None:
    op.execute("DELETE FROM duty_exchange WHERE duty_id IS NULL")
    with op.batch_alter_table("duty_exchange") as b:
        b.drop_index("ix_duty_exchange_peer_id")
        b.drop_index("ix_duty_exchange_requester_id")
        b.drop_constraint("fk_duty_exchange_decided_by", type_="foreignkey")
        b.drop_constraint("uq_duty_exchange_open_key", type_="unique")
        for c in (
            "decision_note",
            "decided_by",
            "decided_at",
            "peer_responded_at",
            "duty_label",
            "duty_type",
            "duty_shift",
            "duty_date",
            "reason",
            "open_key",
        ):
            b.drop_column(c)
        b.alter_column("duty_id", existing_type=sa.Integer(), nullable=False)
