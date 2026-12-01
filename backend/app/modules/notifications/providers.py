"""Delivery channels behind one interface. Selected by `NOTIFICATION_PROVIDER` (comma separated); default "mock".

Each provider's `send()` either returns normally (delivered, or nothing to deliver on this channel) or raises:
  * `TransientError`: try again later (network down, SMTP 4xx, push service 5xx/429);
  * `PermanentError`: retrying cannot help (bad configuration, address refused).

The dispatcher records which channels succeeded, so a retry never re-sends on a channel that already delivered.
"""

from __future__ import annotations

import json
import logging
import re
import smtplib
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any, Protocol

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import PushSubscription

log = logging.getLogger(__name__)


class TransientError(Exception):
    """Delivery failed but may succeed later."""


class PermanentError(Exception):
    """Delivery cannot succeed on this channel."""


@dataclass
class Outbound:
    """A rendered message for one user. `key` is stable per notification and doubles as a de-duplication tag."""

    notification_id: int
    user_id: int
    email: str
    name: str
    title: str
    body: str
    url: str
    key: str = ""


class NotificationProvider(Protocol):
    name: str

    def send(self, session: Session, msg: Outbound) -> None: ...


@dataclass
class MockProvider:
    """Default. Delivers nothing outside the server: the notification row itself is the log (dev inbox screen).
    `sent` keeps the messages of this process, which tests use to count deliveries."""

    name: str = "mock"
    sent: list[Outbound] = field(default_factory=list)

    def send(self, session: Session, msg: Outbound) -> None:
        self.sent.append(msg)
        log.info(
            "mock notification", extra={"notification_id": msg.notification_id, "to": msg.user_id}
        )


@dataclass
class EmailProvider:
    """SMTP delivery. Recipients outside `email_recipient_allowlist` are skipped (logged), so dummy data can never
    reach real people even if the SMTP settings point at a real server."""

    name: str = "email"
    smtp_factory: Callable[..., Any] = smtplib.SMTP

    def send(self, session: Session, msg: Outbound) -> None:
        if not msg.email or not re.match(settings.email_recipient_allowlist, msg.email):
            log.warning(
                "email skipped: recipient not in allowlist",
                extra={"notification_id": msg.notification_id},
            )
            return
        em = EmailMessage()
        em["From"] = settings.smtp_from
        em["To"] = msg.email
        em["Subject"] = msg.title
        em["Message-ID"] = (
            f"<notification-{msg.notification_id}@exam-system>"  # same id on retry: receivers de-dup
        )
        em.set_content(f"{msg.body}\n\n{msg.url}\n")
        try:
            with self.smtp_factory(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                if settings.smtp_starttls:
                    smtp.starttls()
                if settings.smtp_user:
                    smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(em)
        except smtplib.SMTPRecipientsRefused as exc:
            raise PermanentError(f"recipient refused: {msg.email}") from exc
        except smtplib.SMTPResponseException as exc:
            if 400 <= exc.smtp_code < 500:
                raise TransientError(f"SMTP {exc.smtp_code}") from exc
            raise PermanentError(f"SMTP {exc.smtp_code}") from exc
        except (OSError, smtplib.SMTPException) as exc:
            raise TransientError(f"SMTP unavailable: {exc.__class__.__name__}") from exc


@dataclass
class WebPushProvider:
    """Web Push to every browser the user subscribed (service worker `public/sw.js`). Users without a subscription
    are skipped. Expired subscriptions (404/410) are deleted."""

    name: str = "webpush"
    push: Callable[..., Any] | None = None

    def _push_fn(self) -> Callable[..., Any]:
        if self.push is not None:
            return self.push
        try:
            from pywebpush import webpush
        except ImportError as exc:  # pragma: no cover - configuration error
            raise PermanentError(
                "webpush enabled but pywebpush is not installed (pip install '.[push]')"
            ) from exc
        return webpush  # type: ignore[no-any-return]

    def send(self, session: Session, msg: Outbound) -> None:
        if not settings.vapid_private_key:
            raise PermanentError("webpush enabled but VAPID keys are not configured")
        subs = list(
            session.scalars(select(PushSubscription).where(PushSubscription.user_id == msg.user_id))
        )
        if not subs:
            return
        push = self._push_fn()
        data = json.dumps({"title": msg.title, "body": msg.body, "url": msg.url, "tag": msg.key})
        transient: list[str] = []
        for s in subs:
            try:
                push(
                    subscription_info={
                        "endpoint": s.endpoint,
                        "keys": {"p256dh": s.p256dh, "auth": s.auth},
                    },
                    data=data,
                    vapid_private_key=settings.vapid_private_key,
                    vapid_claims={"sub": settings.vapid_subject},
                    ttl=6 * 3600,
                )
            except Exception as exc:  # pywebpush raises WebPushException with .response
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status in (404, 410):
                    session.execute(delete(PushSubscription).where(PushSubscription.id == s.id))
                    continue
                transient.append(f"push {status or exc.__class__.__name__}")
        if transient and len(transient) == len(subs):
            raise TransientError("; ".join(transient)[:200])


_REGISTRY: dict[str, Callable[[], NotificationProvider]] = {
    "mock": MockProvider,
    "email": EmailProvider,
    "webpush": WebPushProvider,
}
_override: list[NotificationProvider] | None = None


def configured() -> list[NotificationProvider]:
    """Providers from settings (or the test override). Unknown names fail loudly at the first dispatch."""
    if _override is not None:
        return _override
    names = [n.strip() for n in settings.notification_provider.split(",") if n.strip()] or ["mock"]
    unknown = [n for n in names if n not in _REGISTRY]
    if unknown:
        raise ValueError(f"Unknown NOTIFICATION_PROVIDER value(s): {', '.join(unknown)}")
    return [_REGISTRY[n]() for n in names]


def use(providers: list[NotificationProvider] | None) -> None:
    """Replace the configured providers (tests, or a custom deployment). `None` restores the settings."""
    global _override
    _override = providers
