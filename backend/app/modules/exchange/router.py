"""Duty exchange endpoints: faculty request / answer / withdraw; Principal dashboard and final decision."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import ExchangeStatus, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.exchange import service

router = APIRouter(tags=["exchange"])
Fac = Depends(require_perm(Perm.EXCHANGE_REQUEST))
Decide = Depends(require_perm(Perm.EXCHANGE_DECIDE))


def _run(fn: Any, *a: Any) -> Any:
    try:
        return fn(*a)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except service.Forbidden as exc:
        raise HTTPException(403, str(exc)) from exc
    except service.ExchangeError as exc:
        raise HTTPException(409, str(exc)) from exc


class RequestIn(BaseModel):
    duty_id: int
    peer_id: int
    reason: str | None = Field(None, max_length=300)


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(None, max_length=300)


@router.get("/exchange/eligible-peers")
def eligible_peers(
    duty_id: int, user: User = Fac, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Faculty who could take this duty now (eligible for the duty type, free in that session, not on leave)."""
    return {"items": _run(service.eligible_peers, session, user, duty_id)}


@router.post("/exchange", status_code=201)
def create(
    body: RequestIn, user: User = Fac, session: Session = Depends(get_session)
) -> dict[str, Any]:
    x = _run(service.request, session, user, body.duty_id, body.peer_id, body.reason)
    return service.to_dict(session, x)


@router.get("/exchange/mine")
def mine(user: User = Fac, session: Session = Depends(get_session)) -> dict[str, Any]:
    return service.mine(session, user)


@router.post("/exchange/{xid}/peer-decision")
def peer_decision(
    xid: int, body: DecisionIn, user: User = Fac, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return service.to_dict(
        session, _run(service.peer_decide, session, user, xid, body.approve, body.note)
    )


@router.post("/exchange/{xid}/withdraw")
def withdraw(xid: int, user: User = Fac, session: Session = Depends(get_session)) -> dict[str, Any]:
    return service.to_dict(session, _run(service.withdraw, session, user, xid))


@router.get("/admin/exchanges")
def dashboard(
    status: ExchangeStatus | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    user: User = Decide,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Principal dashboard: counts, the queue awaiting final approval, and history."""
    out = service.dashboard(
        session, user.institution_id, status.value if status else None, page, size
    )
    out["can_decide"] = bool(user.is_principal)
    return out


@router.post("/admin/exchanges/{xid}/decision")
def decide(
    xid: int, body: DecisionIn, user: User = Decide, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Principal's one-click approve / reject. Approval updates the roster in the same transaction."""
    if not user.is_principal:
        raise HTTPException(403, "Only the Principal can make final swap decisions")
    return service.to_dict(
        session, _run(service.principal_decide, session, user, xid, body.approve, body.note)
    )
