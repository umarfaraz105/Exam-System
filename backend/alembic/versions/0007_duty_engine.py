"""duty engine: faculty leave, duty plan, duty_assignment.plan_id/scope; drop the fixed squad_count setting"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_STATUS = ("PENDING", "RUNNING", "READY", "FAILED", "PUBLISHED", "CLEARED")
_JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "faculty_leave",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("faculty_id", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="APPROVED", nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["user_account.id"]),
        sa.ForeignKeyConstraint(["faculty_id"], ["user_account.id"]),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_leave_faculty_dates", "faculty_leave", ["faculty_id", "start_date", "end_date"]
    )
    op.create_index(op.f("ix_faculty_leave_institution_id"), "faculty_leave", ["institution_id"])
    op.create_table(
        "duty_plan",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column("status", sa.Enum(*_STATUS, name="dutyplanstatus"), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("seating_plan_id", sa.Integer(), nullable=True),
        sa.Column("result", _JSON, nullable=True),
        sa.Column("summary", _JSON, nullable=True),
        sa.Column("stale", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("stale_reason", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["user_account.id"]),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
        sa.ForeignKeyConstraint(["seating_plan_id"], ["seating_plan.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_duty_plan_academic_year"), "duty_plan", ["academic_year"])
    op.create_index(op.f("ix_duty_plan_institution_id"), "duty_plan", ["institution_id"])
    with op.batch_alter_table("duty_assignment") as b:
        b.add_column(sa.Column("plan_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("scope", sa.String(length=100), nullable=True))
        b.create_index(op.f("ix_duty_assignment_plan_id"), ["plan_id"], unique=False)
        b.create_foreign_key("fk_duty_assignment_plan_id", "duty_plan", ["plan_id"], ["id"])
    # only ONE squad is ever formed, so the (never used) squad_count setting is gone
    op.execute("DELETE FROM rule_config WHERE key = 'duty.squad_count'")


def downgrade() -> None:
    with op.batch_alter_table("duty_assignment") as b:
        b.drop_constraint("fk_duty_assignment_plan_id", type_="foreignkey")
        b.drop_index(op.f("ix_duty_assignment_plan_id"))
        b.drop_column("scope")
        b.drop_column("plan_id")
    op.drop_index(op.f("ix_duty_plan_institution_id"), table_name="duty_plan")
    op.drop_index(op.f("ix_duty_plan_academic_year"), table_name="duty_plan")
    op.drop_table("duty_plan")
    op.drop_index(op.f("ix_faculty_leave_institution_id"), table_name="faculty_leave")
    op.drop_index("ix_leave_faculty_dates", table_name="faculty_leave")
    op.drop_table("faculty_leave")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TYPE IF EXISTS dutyplanstatus")
