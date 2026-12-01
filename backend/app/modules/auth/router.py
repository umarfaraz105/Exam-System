"""Auth endpoints: login (with portal check and lockout), me.

Login accepts an email address or, for students, the USN. The optional `portal` says which sign-in page was used:
the public page offers staff / hod / faculty / student; administrators sign in only on the separate admin page
(`portal="admin"`). Without `portal` the call behaves as before (any role, used by scripts and tests).

Lockout: after `LOCK_AFTER` consecutive wrong passwords the account is locked for `LOCK_MINUTES`; the state lives in
`user_account` so the API stays stateless and every replica sees it.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.security import create_token, verify_password
from app.models import Role, User
from app.modules.audit import service as audit
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])

REDIRECT = {
    Role.ADMIN: "/admin",
    Role.FACULTY: "/faculty",
    Role.STUDENT: "/student",
    Role.STAFF: "/staff",
}
LOCK_AFTER = 5
LOCK_MINUTES = 15
Portal = Literal["admin", "staff", "hod", "faculty", "student"]


class LoginIn(BaseModel):
    email: str = Field(min_length=1, description="Email address, or the USN for students")
    password: str
    portal: Portal | None = None


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: Role
    redirect: str


class MeOut(BaseModel):
    id: int
    name: str
    email: str
    role: Role
    department: str | None
    is_hod: bool
    is_dean: bool
    is_phd: bool
    is_principal: bool
    usn: str | None = None
    srn: str | None = None


def _portal_allows(portal: Portal | None, user: User) -> bool:
    if portal is None:
        return True
    return {
        "admin": user.role == Role.ADMIN,
        "staff": user.role == Role.STAFF,
        "hod": user.role == Role.FACULTY and user.is_hod,
        "faculty": user.role == Role.FACULTY,
        "student": user.role == Role.STUDENT,
    }[portal]


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite returns naive datetimes


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, session: Session = Depends(get_session)) -> LoginOut:
    ident = body.email.strip()
    user = session.scalar(
        select(User).where(
            or_(
                func.lower(User.email) == ident.lower(),
                func.upper(User.usn) == ident.upper(),
                func.upper(User.srn) == ident.upper(),
            )
        )
    )
    invalid = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if user is None or not user.is_active:
        raise invalid
    now = datetime.now(UTC)
    if user.locked_until and _aware(user.locked_until) > now:
        mins = max(1, int((_aware(user.locked_until) - now).total_seconds() // 60) + 1)
        raise HTTPException(
            status.HTTP_423_LOCKED,
            f"Account locked after too many failed attempts. Try again in {mins} minute(s) or contact IT support.",
        )
    stored_hash = user.password_hash
    # End the read transaction before the deliberately slow hash check: the database connection goes back to the
    # pool instead of being held for ~1 s per login (under a login rush that exhausted the pool).
    session.commit()
    if not verify_password(body.password, stored_hash):
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= LOCK_AFTER:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            audit.record(
                session, user, "auth.locked", f"user:{user.id}", None, {"minutes": LOCK_MINUTES}
            )
        session.commit()
        raise invalid
    if not _portal_allows(body.portal, user):
        # same status and text as a wrong password: the public page never reveals which accounts are administrators
        # (and a wrong portal must not tell an attacker that the password was right)
        raise invalid
    user.failed_logins = 0
    user.locked_until = None
    if user.role == Role.ADMIN:
        audit.record(session, user, "auth.login", f"user:{user.id}")
    session.commit()
    redirect = "/hod" if body.portal == "hod" else REDIRECT[user.role]
    return LoginOut(
        access_token=create_token(user.id, user.role.value), role=user.role, redirect=redirect
    )


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
