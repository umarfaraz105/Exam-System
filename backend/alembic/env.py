"""Alembic environment. DB URL from settings (override with -x url=...)."""

from sqlalchemy import create_engine

import app.models  # noqa: F401  (register tables)
from alembic import context
from app.core.config import settings
from app.models.base import Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    url = context.get_x_argument(as_dictionary=True).get("url", settings.database_url)
    with create_engine(url).connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
