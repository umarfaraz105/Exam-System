"""Add accuracy_metadata to registration_upload

Phase 12A: OCR v2 Engine with per-entry accuracy tracking

- Add `accuracy_metadata` JSON column to registration_upload
- Stores per_entry_accuracy list and overall_accuracy summary
- Used to display accuracy % in UI and flag entries < 70%

Revision ID: 6a1e2f3c4d5e
Revises: 5421f24672bd
Create Date: 2026-12-21
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "6a1e2f3c4d5e"
down_revision = "5421f24672bd"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # Add accuracy_metadata column to registration_upload
    if is_postgres:
        op.add_column(
            "registration_upload",
            sa.Column("accuracy_metadata", postgresql.JSON, nullable=True),
        )
    else:
        # SQLite / other databases
        op.add_column(
            "registration_upload",
            sa.Column("accuracy_metadata", sa.JSON, nullable=True),
        )


def downgrade() -> None:
    op.drop_column("registration_upload", "accuracy_metadata")
