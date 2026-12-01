"""Admin-only audit log listing (paginated)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import AuditLog, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm

router = APIRouter(prefix="/admin/audit-logs", tags=["audit"])


@router.get("")
def list_audit(
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    action: str | None = None,
    action_prefix: str | None = None,
    user: User = Depends(require_perm(Perm.AUDIT_READ)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    q = select(AuditLog).where(AuditLog.institution_id == user.institution_id)
    if action:
        q = q.where(AuditLog.action == action)
    if action_prefix:
        q = q.where(AuditLog.action.startswith(action_prefix))
    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = session.scalars(
        q.order_by(AuditLog.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    ids = {r.actor_id for r in rows if r.actor_id}
    names = (
        dict(session.execute(select(User.id, User.name).where(User.id.in_(ids))).all())
        if ids
        else {}
    )
    return {
        "total": total,
        "page": page,
        "size": size,
        "items": [
            {
                "id": r.id,
                "actor_id": r.actor_id,
                "actor_name": names.get(r.actor_id) if r.actor_id else None,
                "action": r.action,
                "entity": r.entity,
                "before": r.before,
                "after": r.after,
                "timestamp": r.timestamp.isoformat(),
            }
            for r in rows
        ],
    }
