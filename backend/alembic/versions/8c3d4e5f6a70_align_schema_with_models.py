"""Align schema with models: course_alias timestamps, exam_cycle timestamps, JSON type, composite scope indexes.

Revision ID: 8c3d4e5f6a70
Revises: 7b2c3d4e5f60
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "8c3d4e5f6a70"
down_revision = "7b2c3d4e5f60"
branch_labels = None
depends_on = None


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    # course_alias: timestamps were nullable; the model requires NOT NULL.
    op.execute("UPDATE course_alias SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
    op.execute("UPDATE course_alias SET updated_at = CURRENT_TIMESTAMP WHERE updated_at IS NULL")
    with op.batch_alter_table("course_alias") as batch:
        batch.alter_column("created_at", existing_type=sa.DateTime(timezone=True), nullable=False)
        batch.alter_column("updated_at", existing_type=sa.DateTime(timezone=True), nullable=False)

    # exam_cycle: created_at / closed_at must be timezone-aware; updated_at was missing.
    if _is_postgres():
        op.execute(
            "ALTER TABLE exam_cycle ALTER COLUMN created_at TYPE TIMESTAMP WITH TIME ZONE "
            "USING created_at AT TIME ZONE 'UTC'"
        )
        op.execute(
            "ALTER TABLE exam_cycle ALTER COLUMN closed_at TYPE TIMESTAMP WITH TIME ZONE "
            "USING closed_at AT TIME ZONE 'UTC'"
        )
    op.add_column("exam_cycle", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE exam_cycle SET updated_at = created_at")
    with op.batch_alter_table("exam_cycle") as batch:
        batch.alter_column("updated_at", existing_type=sa.DateTime(timezone=True), nullable=False)

    # registration_upload.accuracy_metadata: model uses plain JSON, migration used JSON with astext_type.
    if _is_postgres():
        op.alter_column(
            "registration_upload",
            "accuracy_metadata",
            existing_type=postgresql.JSON(astext_type=sa.Text()),
            type_=sa.JSON(),
            existing_nullable=True,
            postgresql_using="accuracy_metadata::json",
        )

    # Composite (academic_year, scope) indexes the models now declare.
    op.create_index(
        "ix_order_assignment_year_scope", "order_assignment", ["academic_year", "scope"]
    )
    op.create_index("ix_workflow_step_year_scope", "workflow_step", ["academic_year", "scope"])


def downgrade() -> None:
    op.drop_index("ix_workflow_step_year_scope", table_name="workflow_step")
    op.drop_index("ix_order_assignment_year_scope", table_name="order_assignment")

    if _is_postgres():
        op.alter_column(
            "registration_upload",
            "accuracy_metadata",
            existing_type=sa.JSON(),
            type_=postgresql.JSON(astext_type=sa.Text()),
            existing_nullable=True,
            postgresql_using="accuracy_metadata::json",
        )

    with op.batch_alter_table("exam_cycle") as batch:
        batch.alter_column("updated_at", existing_type=sa.DateTime(timezone=True), nullable=True)
    op.drop_column("exam_cycle", "updated_at")
    if _is_postgres():
        op.execute(
            "ALTER TABLE exam_cycle ALTER COLUMN closed_at TYPE TIMESTAMP WITHOUT TIME ZONE "
            "USING closed_at AT TIME ZONE 'UTC'"
        )
        op.execute(
            "ALTER TABLE exam_cycle ALTER COLUMN created_at TYPE TIMESTAMP WITHOUT TIME ZONE "
            "USING created_at AT TIME ZONE 'UTC'"
        )

    with op.batch_alter_table("course_alias") as batch:
        batch.alter_column("updated_at", existing_type=sa.DateTime(timezone=True), nullable=True)
        batch.alter_column("created_at", existing_type=sa.DateTime(timezone=True), nullable=True)
