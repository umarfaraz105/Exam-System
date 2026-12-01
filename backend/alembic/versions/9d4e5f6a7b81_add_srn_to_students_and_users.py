"""Add srn (student identifier) to student and user_account. Nullable; legacy rows keep usn.

Revision ID: 9d4e5f6a7b81
Revises: 8c3d4e5f6a70
Create Date: 2026-11-23
"""

import sqlalchemy as sa

from alembic import op

revision = "9d4e5f6a7b81"
down_revision = "8c3d4e5f6a70"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("student", sa.Column("srn", sa.String(length=20), nullable=True))
    op.create_unique_constraint("student_srn_key", "student", ["srn"])
    op.add_column("user_account", sa.Column("srn", sa.String(length=20), nullable=True))
    op.create_unique_constraint("user_account_srn_key", "user_account", ["srn"])


def downgrade() -> None:
    op.drop_constraint("user_account_srn_key", "user_account", type_="unique")
    op.drop_column("user_account", "srn")
    op.drop_constraint("student_srn_key", "student", type_="unique")
    op.drop_column("student", "srn")
