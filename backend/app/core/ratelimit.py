"""Per-IP rate limiting for /api/v1, stored in Redis so every API replica shares the same counters (stateless API).

Fixed window of one minute. Login has its own, stricter limit. When Redis is unreachable the request is allowed
(fail open) and a warning is logged: availability of the exam system matters more than throttling during an outage.
Disabled by default (`RATE_LIMIT_ENABLED=false`); the account lockout in auth still applies regardless.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from app.core import cache
from app.core.config import settings

log = logging.getLogger(__name__)


class Limiter:
    """Counts requests per key and window. `client` is any object with `incr(key)` and `expire(key, seconds)`."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client

    def _redis(self) -> Any:
        return self._client if self._client is not None else cache._client()

    def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        """Record one request. Returns (allowed, retry_after_seconds). Fails open on any Redis error."""
        window = int((now if now is not None else time.time()) // 60)
        k = f"rl:{key}:{window}"
        try:
            r = self._redis()
            if r is None:
                return True, 0
            count = int(r.incr(k))
            if count == 1:
                r.expire(k, 65)
        except Exception:  # redis down or misconfigured: never block users because of it
            log.warning("rate limiter unavailable; allowing request", exc_info=False)
            return True, 0
        if count > limit:
            return False, 60 - int((now if now is not None else time.time()) % 60)
        return True, 0


_limiter = Limiter()


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:  # the load balancer appends the real client; the first hop is what the client sent
        return fwd.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


async def middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if not settings.rate_limit_enabled or not request.url.path.startswith("/api/v1/"):
        return await call_next(request)
    ip = client_ip(request)
    if request.url.path == "/api/v1/auth/login" and request.method == "POST":
        ok, retry = _limiter.hit(f"login:{ip}", settings.rate_limit_login_per_minute)
    else:
        ok, retry = _limiter.hit(f"api:{ip}", settings.rate_limit_api_per_minute)
    if not ok:
        return JSONResponse(
            {"detail": "Too many requests. Please wait a minute and try again."},
            status_code=429,
            headers={"Retry-After": str(retry)},
        )
    return await call_next(request)
