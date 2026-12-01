"""formal orders (Phase 8): batches, admin template overrides, QP/valuation assignments, order tracking columns"""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

_TYPE = postgresql.ENUM(
    "QP_SETTING", "SUPERVISION", "VALUATION", name="ordertype", create_type=False
)
_JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
_TABLES = ("order_batch", "order_template", "order_assignment")


def _core() -> list[Any]:
    return [
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
    ]


def upgrade() -> None:
    op.create_table(
        "order_batch",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column("order_type", _TYPE, nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("done", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("superseded", sa.Integer(), nullable=False),
        sa.Column("unchanged", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        *_core(),
        sa.ForeignKeyConstraint(["created_by"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "order_template",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        *_core(),
        sa.ForeignKeyConstraint(["updated_by"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("institution_id", "name"),
    )
    op.create_table(
        "order_assignment",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column("order_type", _TYPE, nullable=False),
        sa.Column("course_code", sa.String(length=20), nullable=False),
        sa.Column("faculty_id", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("remarks", sa.String(length=300), nullable=True),
        *_core(),
        sa.ForeignKeyConstraint(["course_code"], ["course.course_code"]),
        sa.ForeignKeyConstraint(["faculty_id"], ["user_account.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "institution_id", "academic_year", "order_type", "course_code", "faculty_id"
        ),
    )
    op.create_index("ix_order_assignment_faculty_id", "order_assignment", ["faculty_id"])
    for t in _TABLES:
        op.create_index(f"ix_{t}_institution_id", t, ["institution_id"])
    with op.batch_alter_table("exam_order") as b:
        b.add_column(
            sa.Column("academic_year", sa.String(length=9), server_default="", nullable=False)
        )
        b.add_column(sa.Column("order_no", sa.String(length=80), nullable=True))
        b.add_column(sa.Column("revision", sa.Integer(), server_default="0", nullable=False))
        b.add_column(sa.Column("details", _JSON, nullable=True))
        b.add_column(sa.Column("content_hash", sa.String(length=64), nullable=True))
        b.add_column(sa.Column("batch_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("viewed_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("error", sa.String(length=300), nullable=True))
        b.create_unique_constraint("uq_exam_order_order_no", ["order_no"])
        b.create_foreign_key("fk_exam_order_batch_id", "order_batch", ["batch_id"], ["id"])
        b.create_index("ix_exam_order_batch_id", ["batch_id"])
        b.create_index("ix_order_year_type_status", ["academic_year", "type", "status"])


def downgrade() -> None:
    with op.batch_alter_table("exam_order") as b:
        b.drop_index("ix_order_year_type_status")
        b.drop_index("ix_exam_order_batch_id")
        b.drop_constraint("fk_exam_order_batch_id", type_="foreignkey")
        b.drop_constraint("uq_exam_order_order_no", type_="unique")
        for c in (
            "error",
            "viewed_at",
            "issued_at",
            "batch_id",
            "content_hash",
            "details",
            "revision",
            "order_no",
            "academic_year",
        ):
            b.drop_column(c)
    for t in _TABLES:
        op.drop_index(f"ix_{t}_institution_id", table_name=t)
    op.drop_index("ix_order_assignment_faculty_id", table_name="order_assignment")
    op.drop_table("order_assignment")
    op.drop_table("order_template")
    op.drop_table("order_batch")
