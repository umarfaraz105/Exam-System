"""registration types, session times table, exam end time"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

_SHIFT = postgresql.ENUM("MORNING", "AFTERNOON", name="shift", create_type=False)


def upgrade() -> None:
    op.create_table(
        "exam_session",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=2), nullable=False),
        sa.Column("shift", _SHIFT, nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institution.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("institution_id", "shift"),
    )
    op.create_index(op.f("ix_exam_session_institution_id"), "exam_session", ["institution_id"])
    # seed default session times (FN 09:30, AN 14:00) for institutions that already exist
    op.execute(
        "INSERT INTO exam_session (code, shift, start_time, institution_id, created_at, updated_at) "
        "SELECT 'FN', 'MORNING', '09:30:00', id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP FROM institution"
    )
    op.execute(
        "INSERT INTO exam_session (code, shift, start_time, institution_id, created_at, updated_at) "
        "SELECT 'AN', 'AFTERNOON', '14:00:00', id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP FROM institution"
    )
    # drop the superseded shift-time rule keys (replaced by exam_session)
    op.execute(
        "DELETE FROM rule_config WHERE key IN ('exam.shift.morning_start', 'exam.shift.afternoon_start')"
    )

    with op.batch_alter_table("course_registration") as b:
        b.add_column(
            sa.Column(
                "registration_type", sa.String(length=10), server_default="REGULAR", nullable=False
            )
        )
        b.add_column(
            sa.Column("semester_mismatch", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        b.add_column(
            sa.Column("status", sa.String(length=20), server_default="APPROVED", nullable=False)
        )
        b.add_column(
            sa.Column("source", sa.String(length=20), server_default="HOD_UPLOAD", nullable=False)
        )
        b.add_column(sa.Column("requested_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("approved_by", sa.Integer(), nullable=True))
        b.create_foreign_key(
            "fk_course_registration_requested_by", "user_account", ["requested_by"], ["id"]
        )
        b.create_foreign_key(
            "fk_course_registration_approved_by", "user_account", ["approved_by"], ["id"]
        )
    op.add_column("exam", sa.Column("end_time", sa.Time(), nullable=True))
    with op.batch_alter_table("registration_upload") as b:
        b.add_column(sa.Column("warning_rows", sa.Integer(), server_default="0", nullable=False))
        b.add_column(sa.Column("warnings_confirmed_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("warnings_confirmed_at", sa.DateTime(timezone=True), nullable=True))
        b.create_foreign_key(
            "fk_registration_upload_warnings_confirmed_by",
            "user_account",
            ["warnings_confirmed_by"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("registration_upload") as b:
        b.drop_column("warnings_confirmed_at")
        b.drop_column("warnings_confirmed_by")
        b.drop_column("warning_rows")
    op.drop_column("exam", "end_time")
    with op.batch_alter_table("course_registration") as b:
        for col in (
            "approved_by",
            "requested_by",
            "source",
            "status",
            "semester_mismatch",
            "registration_type",
        ):
            b.drop_column(col)
    op.drop_index(op.f("ix_exam_session_institution_id"), table_name="exam_session")
    op.drop_table("exam_session")
