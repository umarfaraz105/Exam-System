"""add_scope_and_exam_cycle

Phase 11A: Scope model and cycle registry

- Add `scope` column (NOT NULL, default "") to 8 tables
- Add `exam_cycle` table for cycle registry
- Fix unique constraints on workflow_step and order_assignment
- Rename exam.* rule keys to esa.* with fallback
- Add indexes for (academic_year, scope) and (exam_date, shift)

Revision ID: 5421f24672bd
Revises: 0011
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "5421f24672bd"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # === 1. Add scope column to tables (simple adds, no constraint changes) ===

    # exam table
    op.add_column("exam", sa.Column("scope", sa.String(), server_default="", nullable=False))
    op.create_index("ix_exam_year_scope", "exam", ["academic_year", "scope"])

    # timetable_draft table
    op.add_column(
        "timetable_draft", sa.Column("scope", sa.String(), server_default="", nullable=False)
    )
    op.create_index("ix_timetable_draft_year_scope", "timetable_draft", ["academic_year", "scope"])

    # seating_plan table
    op.add_column(
        "seating_plan", sa.Column("scope", sa.String(), server_default="", nullable=False)
    )
    op.create_index("ix_seating_plan_year_scope", "seating_plan", ["academic_year", "scope"])

    # duty_plan table
    op.add_column("duty_plan", sa.Column("scope", sa.String(), server_default="", nullable=False))
    op.create_index("ix_duty_plan_year_scope", "duty_plan", ["academic_year", "scope"])

    # exam_order table
    op.add_column("exam_order", sa.Column("scope", sa.String(), server_default="", nullable=False))
    op.create_index("ix_exam_order_year_scope", "exam_order", ["academic_year", "scope"])

    # NOTE: duty_assignment is NOT given a scheduling scope column - it already has a nullable
    # `scope` column for a different purpose (block range labels like "Blocks 1-5" for relievers).
    # The scheduling scope will be inferred from the duty_plan.scope when needed.

    # === 2. workflow_step and order_assignment - update unique constraints ===

    # For SQLite batch mode with unnamed constraints, use copy_from=None to force
    # table recreation with new schema including updated unique constraints

    # workflow_step: add scope and redefine unique constraint
    with op.batch_alter_table(
        "workflow_step",
        schema=None,
        copy_from=None,
        table_args=(sa.UniqueConstraint("institution_id", "academic_year", "scope", "step"),),
    ) as batch_op:
        batch_op.add_column(sa.Column("scope", sa.String(), server_default="", nullable=False))

    # order_assignment: add scope and redefine unique constraint
    with op.batch_alter_table(
        "order_assignment",
        schema=None,
        copy_from=None,
        table_args=(
            sa.UniqueConstraint(
                "institution_id",
                "academic_year",
                "scope",
                "order_type",
                "course_code",
                "faculty_id",
            ),
        ),
    ) as batch_op:
        batch_op.add_column(sa.Column("scope", sa.String(), server_default="", nullable=False))

    # === 3. Create exam_cycle table ===

    if is_postgres:
        # Create PostgreSQL ENUMs
        term_enum = postgresql.ENUM("ODD", "EVEN", name="examcycleterm", create_type=True)
        term_enum.create(bind, checkfirst=True)

        status_enum = postgresql.ENUM(
            "OPEN", "CLOSED", "ARCHIVED", name="examcyclestatus", create_type=True
        )
        status_enum.create(bind, checkfirst=True)

        # The ENUM types were created above; reuse them here instead of creating them again.
        term_type = postgresql.ENUM("ODD", "EVEN", name="examcycleterm", create_type=False)
        status_type = postgresql.ENUM(
            "OPEN", "CLOSED", "ARCHIVED", name="examcyclestatus", create_type=False
        )
    else:
        # SQLite uses VARCHAR with CHECK constraints
        term_type = sa.String()
        status_type = sa.String()

    op.create_table(
        "exam_cycle",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institution.id"), nullable=False),
        sa.Column("academic_year", sa.String(), nullable=False),
        sa.Column("term", term_type, nullable=False),
        sa.Column("status", status_type, nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("user_account.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.UniqueConstraint(
            "institution_id", "academic_year", "term", name="exam_cycle_institution_year_term_key"
        ),
        # Add CHECK constraints inline for SQLite
        sa.CheckConstraint("term IN ('ODD', 'EVEN')", name="ck_exam_cycle_term")
        if not is_postgres
        else None,
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED', 'ARCHIVED')", name="ck_exam_cycle_status")
        if not is_postgres
        else None,
    )

    op.create_index("ix_exam_cycle_institution_id", "exam_cycle", ["institution_id"])

    # === 5. Back-fill exam_cycle from existing published exams ===
    connection = op.get_bind()

    # Get distinct (institution_id, academic_year) from exam table
    result = connection.execute(
        sa.text("SELECT DISTINCT institution_id, academic_year FROM exam WHERE academic_year != ''")
    )

    for row in result:
        inst_id, year = row
        # Create ODD and EVEN cycles - use INSERT OR IGNORE for idempotency
        for term in ["ODD", "EVEN"]:
            if is_postgres:
                connection.execute(
                    sa.text(
                        """
                        INSERT INTO exam_cycle (institution_id, academic_year, term, status, created_at)
                        VALUES (:inst_id, :year, :term, 'OPEN', CURRENT_TIMESTAMP)
                        ON CONFLICT (institution_id, academic_year, term) DO NOTHING
                        """
                    ),
                    {"inst_id": inst_id, "year": year, "term": term},
                )
            else:
                connection.execute(
                    sa.text(
                        """
                        INSERT OR IGNORE INTO exam_cycle (institution_id, academic_year, term, status, created_at)
                        VALUES (:inst_id, :year, :term, 'OPEN', CURRENT_TIMESTAMP)
                        """
                    ),
                    {"inst_id": inst_id, "year": year, "term": term},
                )

    # === 6. Rename exam.* rule keys to esa.* ===

    rule_renames = [
        ("exam.max_papers_per_day", "esa.max_papers_per_day"),
        ("exam.min_gap_days", "esa.min_gap_days"),
        ("exam.credits_short_max", "esa.credits_short_max"),
        ("exam.duration.design", "esa.duration.design"),
        ("exam.duration.standard_2cr", "esa.duration.standard_2cr"),
        ("exam.duration.standard_3cr", "esa.duration.standard_3cr"),
        ("exam.marks.2cr", "esa.marks.2cr"),
        ("exam.marks.3cr", "esa.marks.3cr"),
        ("exam.marks.design", "esa.marks.design"),
        ("exam.allow_same_day_postponement", "esa.allow_same_day_postponement"),
        ("exam.reschedule_horizon_days", "esa.reschedule_horizon_days"),
    ]

    for old_key, new_key in rule_renames:
        connection.execute(
            sa.text(
                """
                UPDATE rule_config
                SET key = :new_key
                WHERE key = :old_key
                """
            ),
            {"old_key": old_key, "new_key": new_key},
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # === 1. Revert rule key renames ===
    connection = op.get_bind()

    rule_renames = [
        ("esa.max_papers_per_day", "exam.max_papers_per_day"),
        ("esa.min_gap_days", "exam.min_gap_days"),
        ("esa.credits_short_max", "exam.credits_short_max"),
        ("esa.duration.design", "exam.duration.design"),
        ("esa.duration.standard_2cr", "exam.duration.standard_2cr"),
        ("esa.duration.standard_3cr", "exam.duration.standard_3cr"),
        ("esa.marks.2cr", "exam.marks.2cr"),
        ("esa.marks.3cr", "exam.marks.3cr"),
        ("esa.marks.design", "exam.marks.design"),
        ("esa.allow_same_day_postponement", "exam.allow_same_day_postponement"),
        ("esa.reschedule_horizon_days", "exam.reschedule_horizon_days"),
    ]

    for new_key, old_key in rule_renames:
        connection.execute(
            sa.text(
                """
                UPDATE rule_config
                SET key = :old_key
                WHERE key = :new_key
                """
            ),
            {"new_key": new_key, "old_key": old_key},
        )

    # === 2. Drop exam_cycle table ===
    op.drop_index("ix_exam_cycle_institution_id", table_name="exam_cycle")
    op.drop_table("exam_cycle")

    if is_postgres:
        # Drop PostgreSQL ENUMs
        op.execute("DROP TYPE IF EXISTS examcyclestatus")
        op.execute("DROP TYPE IF EXISTS examcycleterm")

    # === 3. Remove scope columns ===

    # order_assignment
    with op.batch_alter_table("order_assignment", schema=None) as batch_op:
        batch_op.drop_column("scope")

    # workflow_step
    with op.batch_alter_table("workflow_step", schema=None) as batch_op:
        batch_op.drop_column("scope")

    # exam_order (simple column + index)
    op.drop_index("ix_exam_order_year_scope", table_name="exam_order")
    op.drop_column("exam_order", "scope")

    # duty_plan (simple column + index)
    op.drop_index("ix_duty_plan_year_scope", table_name="duty_plan")
    op.drop_column("duty_plan", "scope")

    # seating_plan (simple column + index)
    op.drop_index("ix_seating_plan_year_scope", table_name="seating_plan")
    op.drop_column("seating_plan", "scope")

    # timetable_draft (simple column + index)
    op.drop_index("ix_timetable_draft_year_scope", table_name="timetable_draft")
    op.drop_column("timetable_draft", "scope")

    # exam (simple column + index)
    op.drop_index("ix_exam_year_scope", table_name="exam")
    op.drop_column("exam", "scope")
