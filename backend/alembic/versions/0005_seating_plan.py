"""seating plan"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_STATUS = ("PENDING", "RUNNING", "READY", "FAILED", "CONFIRMED", "SUPERSEDED")


def upgrade() -> None:
    op.create_table(
        "seating_plan",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column("status", sa.Enum(*_STATUS, name="planstatus"), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column(
            "summary",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.Column("storage_key", sa.String(length=300), nullable=True),
        sa.Column("stale", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("stale_reason", sa.Text(), nullable=True),
        sa.Column(
            "pdfs",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["user_account.id"]),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_seating_plan_academic_year"), "seating_plan", ["academic_year"])
    op.create_index(op.f("ix_seating_plan_institution_id"), "seating_plan", ["institution_id"])
    with op.batch_alter_table("block") as b:
        b.add_column(sa.Column("plan_id", sa.Integer(), nullable=True))
        b.create_index(op.f("ix_block_plan_id"), ["plan_id"], unique=False)
        b.create_foreign_key("fk_block_plan_id", "seating_plan", ["plan_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("block") as b:
        b.drop_constraint("fk_block_plan_id", type_="foreignkey")
        b.drop_index(op.f("ix_block_plan_id"))
        b.drop_column("plan_id")
    op.drop_index(op.f("ix_seating_plan_institution_id"), table_name="seating_plan")
    op.drop_index(op.f("ix_seating_plan_academic_year"), table_name="seating_plan")
    op.drop_table("seating_plan")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TYPE IF EXISTS planstatus")
