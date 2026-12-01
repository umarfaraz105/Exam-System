"""Audit service. Call record() inside the same transaction as the change it describes."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def record(
    session: Session,
    actor: User | None,
    action: str,
    entity: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit row (who, what, when, before/after). Committed with caller's txn."""
    row = AuditLog(
        institution_id=actor.institution_id if actor else 1,
        actor_id=actor.id if actor else None,
        action=action,
        entity=entity,
        before=before,
        after=after,
        timestamp=datetime.now(UTC),
    )
    session.add(row)
    return row
