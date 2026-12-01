"""Basic metrics in Prometheus text format at /metrics: request counts and latency per route template and status,
plus process uptime. Counters are per process; Prometheus scrapes every replica and sums them.

Error tracking: `report_error(exc)` is the hook the unhandled-error handler calls. It always logs with the request id;
if `SENTRY_DSN` is set and the `sentry-sdk` package is installed, it is also sent to Sentry (optional, no hard dependency).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict

from app.core.config import settings

log = logging.getLogger(__name__)
_lock = threading.Lock()
_started = time.time()
_count: dict[tuple[str, str, int], int] = defaultdict(int)
_latency: dict[tuple[str, str], float] = defaultdict(float)
_errors = 0
_sentry_ready: bool | None = None


def observe(method: str, route: str, status: int, seconds: float) -> None:
    global _errors
    with _lock:
        _count[(method, route, status)] += 1
        _latency[(method, route)] += seconds
        if status >= 500:
            _errors += 1


def report_error(exc: BaseException) -> None:
    """Called for every unhandled exception. Logged; forwarded to Sentry when configured."""
    global _sentry_ready, _errors
    with _lock:
        _errors += 1  # the metrics middleware cannot see these 500s (they are produced outside it), so count here
    log.error("unhandled exception: %s", exc.__class__.__name__, exc_info=exc)
    if not settings.sentry_dsn:
        return
    if _sentry_ready is None:
        try:
            import sentry_sdk

            sentry_sdk.init(
                dsn=settings.sentry_dsn, traces_sample_rate=0.0, environment=settings.app_env
            )
            _sentry_ready = True
        except ImportError:
            log.warning("SENTRY_DSN is set but sentry-sdk is not installed; errors are logged only")
            _sentry_ready = False
    if _sentry_ready:
        import sentry_sdk

        sentry_sdk.capture_exception(exc)


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def render() -> str:
    lines = [
        "# HELP http_requests_total Requests by method, route template and status.",
        "# TYPE http_requests_total counter",
    ]
    with _lock:
        for (m, r, s), n in sorted(_count.items()):
            lines.append(
                f'http_requests_total{{method="{_esc(m)}",route="{_esc(r)}",status="{s}"}} {n}'
            )
        lines += [
            "# HELP http_request_seconds_sum Total request time by route.",
            "# TYPE http_request_seconds_sum counter",
        ]
        for (m, r), sec in sorted(_latency.items()):
            lines.append(
                f'http_request_seconds_sum{{method="{_esc(m)}",route="{_esc(r)}"}} {sec:.6f}'
            )
        lines += [
            "# HELP http_server_errors_total Responses with status 5xx.",
            "# TYPE http_server_errors_total counter",
            f"http_server_errors_total {_errors}",
            "# HELP process_uptime_seconds Seconds since this process started.",
            "# TYPE process_uptime_seconds gauge",
            f"process_uptime_seconds {time.time() - _started:.1f}",
        ]
    return "\n".join(lines) + "\n"


def reset() -> None:
    """Tests only."""
    global _errors
    with _lock:
        _count.clear()
        _latency.clear()
        _errors = 0
