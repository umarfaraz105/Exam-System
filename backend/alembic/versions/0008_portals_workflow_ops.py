"""portals: STAFF role, login lockout, workflow sign-offs, rule presets, hall readiness"""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

_SHIFT = postgresql.ENUM("MORNING", "AFTERNOON", name="shift", create_type=False)
_JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


_TABLES = ("workflow_step", "rule_preset", "hall_readiness")


def _core() -> list[Any]:
    return [
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
    ]


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # ADD VALUE cannot run inside a transaction block on older PostgreSQL versions
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE role ADD VALUE IF NOT EXISTS 'STAFF'")
    op.add_column(
        "user_account",
        sa.Column("failed_logins", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "user_account", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "workflow_step",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column("step", sa.String(length=30), nullable=False),
        sa.Column("done_by", sa.Integer(), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=False),
        *_core(),
        sa.ForeignKeyConstraint(["done_by"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("institution_id", "academic_year", "step"),
    )
    op.create_table(
        "rule_preset",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("values", _JSON, nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        *_core(),
        sa.ForeignKeyConstraint(["created_by"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("institution_id", "name"),
    )
    op.create_table(
        "hall_readiness",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("exam_date", sa.Date(), nullable=False),
        sa.Column("shift", _SHIFT, nullable=False),
        sa.Column("ready", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("seating_printed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("attendance_printed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        *_core(),
        sa.ForeignKeyConstraint(["room_id"], ["room.id"]),
        sa.ForeignKeyConstraint(["updated_by"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("room_id", "exam_date", "shift"),
    )
    op.create_index("ix_hall_readiness_room_id", "hall_readiness", ["room_id"])
    for t in _TABLES:
        op.create_index(f"ix_{t}_institution_id", t, ["institution_id"])


def downgrade() -> None:
    for t in _TABLES:
        op.drop_index(f"ix_{t}_institution_id", table_name=t)
    op.drop_index("ix_hall_readiness_room_id", table_name="hall_readiness")
    op.drop_table("hall_readiness")
    op.drop_table("rule_preset")
    op.drop_table("workflow_step")
    op.drop_column("user_account", "locked_until")
    op.drop_column("user_account", "failed_logins")
    if op.get_bind().dialect.name == "postgresql":
        # PostgreSQL cannot drop an enum value: move STAFF users to FACULTY (deactivated), then rebuild the type.
        op.execute(
            "UPDATE user_account SET role = 'FACULTY', is_active = false WHERE role = 'STAFF'"
        )
        op.execute("ALTER TYPE role RENAME TO role_old")
        op.execute("CREATE TYPE role AS ENUM ('ADMIN', 'FACULTY', 'STUDENT')")
        op.execute("ALTER TABLE user_account ALTER COLUMN role TYPE role USING role::text::role")
        op.execute("DROP TYPE role_old")
