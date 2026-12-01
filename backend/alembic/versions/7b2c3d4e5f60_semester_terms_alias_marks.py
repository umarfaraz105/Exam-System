"""Phase 12B: course marks and course_alias table

- course.marks: nullable integer (printed marks; drives exam duration)
- course_alias: old_code -> new_code effective from an academic year

Revision ID: 7b2c3d4e5f60
Revises: 6a1e2f3c4d5e
Create Date: 2026-12-22
"""

import sqlalchemy as sa

from alembic import op

revision = "7b2c3d4e5f60"
down_revision = "6a1e2f3c4d5e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("course", sa.Column("marks", sa.Integer(), nullable=True))
    op.create_table(
        "course_alias",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "institution_id",
            sa.Integer(),
            sa.ForeignKey("institution.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("old_code", sa.String(20), nullable=False, index=True),
        sa.Column("new_code", sa.String(20), nullable=False),
        sa.Column("effective_from_year", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "institution_id", "old_code", "effective_from_year", name="uq_course_alias_old_year"
        ),
    )


def downgrade() -> None:
    op.drop_table("course_alias")
    op.drop_column("course", "marks")
