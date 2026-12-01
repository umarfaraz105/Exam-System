"""Notification endpoints: the user's own list, Web Push subscriptions, and the admin delivery log (dev inbox)."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import User
from app.modules.auth.deps import get_current_user, require_perm
from app.modules.auth.permissions import Perm
from app.modules.notifications import service, tasks

router = APIRouter(tags=["notifications"])
Admin = Depends(require_perm(Perm.NOTIFY_MANAGE))
Me = Depends(get_current_user)


@router.get("/me/notifications")
def my_notifications(
    limit: int = Query(20, ge=1, le=100),
    academic_year: str | None = Query(None),
    user: User = Me,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Messages already due for me (future reminders and cancelled ones are hidden), with the unread count.

    When academic_year is provided, only notifications for that cycle are returned — plus
    cycle.closed and cycle.archived notifications which are always shown for context.
    """
    return service.my_notifications(session, user, limit, academic_year=academic_year)


@router.post("/me/notifications/read")
def mark_read(user: User = Me, session: Session = Depends(get_session)) -> dict[str, int]:
    return {"marked": service.mark_read(session, user)}


@router.get("/push/config")
def push_config(user: User = Me) -> dict[str, Any]:
    """Whether Web Push is switched on, and the VAPID public key the browser needs to subscribe."""
    return service.push_config()


class Keys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=500, pattern=r"^https://")
    keys: Keys


@router.post("/me/push-subscriptions", status_code=201)
def subscribe(
    body: SubscriptionIn, request: Request, user: User = Me, session: Session = Depends(get_session)
) -> dict[str, bool]:
    if not service.push_config()["enabled"]:
        raise HTTPException(409, "Push notifications are not enabled on this server")
    service.subscribe(
        session,
        user,
        body.endpoint,
        body.keys.p256dh,
        body.keys.auth,
        request.headers.get("user-agent"),
    )
    return {"subscribed": True}


class EndpointIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=500)


@router.post("/me/push-subscriptions/remove")
def unsubscribe(
    body: EndpointIn, user: User = Me, session: Session = Depends(get_session)
) -> dict[str, int]:
    return {"removed": service.unsubscribe(session, user, body.endpoint)}


@router.get("/admin/notifications")
def inbox(
    status: str | None = None,
    type: str | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Delivery log: every message with status, attempts, last error and the channels that delivered it."""
    return service.inbox(session, user.institution_id, status, type, q, page, size)


@router.post("/admin/notifications/dispatch")
def dispatch_now(user: User = Admin, session: Session = Depends(get_session)) -> dict[str, int]:
    """Send what is due now (the beat does this every minute; this is for local runs and checks)."""
    return service.dispatch_due(session, user.institution_id)


class YearIn(BaseModel):
    academic_year: str = Field(pattern=r"^\d{4}-\d{2}$")


@router.post("/admin/notifications/reconcile")
def reconcile(
    body: YearIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Rebuild the year's reminders from the current timetable and roster (also runs automatically)."""
    return service.reconcile_reminders(session, user.institution_id, body.academic_year)


@router.post("/admin/notifications/{nid}/retry")
def retry(nid: int, user: User = Admin, session: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        n = service.retry(session, nid, user.institution_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": n.id, "status": n.status}


__all__ = ["router", "tasks"]
