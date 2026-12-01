"""Declarative base and shared mixins (tenant + timestamps on every core table)."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JsonType = JSON().with_variant(JSONB(), "postgresql")


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JsonType, list[dict[str, Any]]: JsonType}


class CoreMixin:
    """institution_id (tenant), created_at, updated_at on every core table."""

    institution_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("institution.id"), nullable=False, index=True, default=1
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
