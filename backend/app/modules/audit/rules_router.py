"""Rule config endpoints (admin). Every write is audited with before/after."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.rules_store import DEFAULT_RULES
from app.models import RuleConfig, User
from app.modules.audit import service as audit
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm

router = APIRouter(prefix="/admin/rules", tags=["rules"])


class RuleIn(BaseModel):
    value: str
    description: str | None = None


@router.get("")
def list_rules(
    user: User = Depends(require_perm(Perm.RULES_READ)), session: Session = Depends(get_session)
) -> dict[str, Any]:
    rows = {
        r.key: r
        for r in session.scalars(
            select(RuleConfig).where(RuleConfig.institution_id == user.institution_id)
        )
    }
    return {
        k: {
            "value": rows[k].value if k in rows else d[0],
            "description": d[1],
            "overridden": k in rows,
        }
        for k, d in DEFAULT_RULES.items()
    }


@router.put("/{key}")
def put_rule(
    key: str,
    body: RuleIn,
    user: User = Depends(require_perm(Perm.RULES_WRITE)),
    session: Session = Depends(get_session),
) -> dict[str, str]:
    if key not in DEFAULT_RULES:
        raise HTTPException(404, "Unknown rule key")
    row = session.scalar(
        select(RuleConfig).where(
            RuleConfig.institution_id == user.institution_id, RuleConfig.key == key
        )
    )
    before = {"value": row.value} if row else {"value": DEFAULT_RULES[key][0]}
    if row is None:
        row = RuleConfig(
            institution_id=user.institution_id,
            key=key,
            value=body.value,
            description=body.description or DEFAULT_RULES[key][1],
        )
        session.add(row)
    else:
        row.value = body.value
        if body.description is not None:
            row.description = body.description
    audit.record(session, user, "rule.update", f"rule:{key}", before, {"value": body.value})
    session.commit()
    return {"key": key, "value": body.value}
