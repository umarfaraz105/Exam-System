"""Add backlog_batch and backlog_schedule: per-student ESA backlog scheduling, one batch per exam cycle.

Revision ID: ab2c3d4e5f61
Revises: 9d4e5f6a7b81
Create Date: 2026-11-24
"""

import sqlalchemy as sa

from alembic import op

revision = "ab2c3d4e5f61"
down_revision = "9d4e5f6a7b81"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "backlog_batch",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institution.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column("term", sa.String(length=4), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=True),
        sa.Column("policy", sa.JSON(), nullable=True),
    )
    op.create_index("ix_backlog_batch_institution_id", "backlog_batch", ["institution_id"])
    op.create_index(
        "ix_backlog_batch_cycle", "backlog_batch", ["institution_id", "academic_year", "term"]
    )

    op.create_table(
        "backlog_schedule",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institution.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("batch_id", sa.Integer(), sa.ForeignKey("backlog_batch.id"), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column("term", sa.String(length=4), nullable=False),
        sa.Column("usn", sa.String(length=20), sa.ForeignKey("student.usn"), nullable=False),
        sa.Column("course_code", sa.String(length=20), nullable=False),
        sa.Column("subject_name", sa.String(length=200), nullable=False),
        sa.Column("regular_semester", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("rule_used", sa.Integer(), nullable=False),
        sa.Column("matched_code", sa.String(length=20), nullable=True),
        sa.Column("exam_date", sa.Date(), nullable=True),
        sa.Column("shift", sa.String(length=12), nullable=True),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("end_time", sa.Time(), nullable=True),
        sa.Column("room_id", sa.Integer(), sa.ForeignKey("room.id"), nullable=True),
        sa.Column("room_label", sa.String(length=60), nullable=True),
        sa.Column("invigilator_id", sa.Integer(), sa.ForeignKey("user_account.id"), nullable=True),
        sa.Column("escalation_reason", sa.Text(), nullable=True),
        sa.UniqueConstraint("batch_id", "usn", "course_code", name="backlog_schedule_batch_usn_code_key"),
    )
    op.create_index("ix_backlog_schedule_institution_id", "backlog_schedule", ["institution_id"])
    op.create_index("ix_backlog_schedule_batch_id", "backlog_schedule", ["batch_id"])
    op.create_index("ix_backlog_schedule_usn", "backlog_schedule", ["usn"])
    op.create_index(
        "ix_backlog_schedule_cycle", "backlog_schedule", ["institution_id", "academic_year", "term"]
    )


def downgrade() -> None:
    op.drop_index("ix_backlog_schedule_cycle", table_name="backlog_schedule")
    op.drop_index("ix_backlog_schedule_usn", table_name="backlog_schedule")
    op.drop_index("ix_backlog_schedule_batch_id", table_name="backlog_schedule")
    op.drop_index("ix_backlog_schedule_institution_id", table_name="backlog_schedule")
    op.drop_table("backlog_schedule")
    op.drop_index("ix_backlog_batch_cycle", table_name="backlog_batch")
    op.drop_index("ix_backlog_batch_institution_id", table_name="backlog_batch")
    op.drop_table("backlog_batch")
