"""room usable capacity + per-room per-session availability; seating rule key rename"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

_SHIFT = postgresql.ENUM("MORNING", "AFTERNOON", name="shift", create_type=False)


def upgrade() -> None:
    op.add_column("room", sa.Column("usable_capacity", sa.Integer(), nullable=True))
    op.create_table(
        "room_availability",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("exam_date", sa.Date(), nullable=False),
        sa.Column("shift", _SHIFT, nullable=False),
        sa.Column("available", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("usable_capacity", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["room.id"]),
        sa.ForeignKeyConstraint(["updated_by"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("room_id", "exam_date", "shift"),
    )
    op.create_index("ix_room_avail_date_shift", "room_availability", ["exam_date", "shift"])
    op.create_index(
        op.f("ix_room_availability_institution_id"), "room_availability", ["institution_id"]
    )
    op.create_index(op.f("ix_room_availability_room_id"), "room_availability", ["room_id"])
    # the soft-rule setting is now minimize_same_branch + branch_penalty_weight; drop the superseded override
    op.execute("DELETE FROM rule_config WHERE key = 'seating.prefer_mixed_departments'")


def downgrade() -> None:
    op.drop_index(op.f("ix_room_availability_room_id"), table_name="room_availability")
    op.drop_index(op.f("ix_room_availability_institution_id"), table_name="room_availability")
    op.drop_index("ix_room_avail_date_shift", table_name="room_availability")
    op.drop_table("room_availability")
    with op.batch_alter_table("room") as b:
        b.drop_column("usable_capacity")
