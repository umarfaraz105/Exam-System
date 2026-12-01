"""add phone to user_account

Revision ID: bc3d4e5f6a72
Revises: ab2c3d4e5f61
Create Date: 2024-01-01 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "bc3d4e5f6a72"
down_revision = "ab2c3d4e5f61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_account",
        sa.Column("phone", sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_account", "phone")
