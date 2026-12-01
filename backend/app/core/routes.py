"""The full route table of the application, including routes inside included routers.

FastAPI 0.159 keeps included routers as wrappers; `effective_route_contexts()` yields every endpoint with its full
path, methods, dependencies and compiled path regex. Used by metrics (route template labels) and by the security test
(every endpoint must check who is calling).
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Any


def _contexts(app: Any) -> Iterator[Any]:
    for r in app.routes:
        if hasattr(r, "effective_route_contexts"):
            yield from r.effective_route_contexts()
        elif hasattr(r, "path_regex") and hasattr(r, "methods"):
            yield r


@lru_cache(maxsize=4)
def _cached(app_id: int, app: Any) -> tuple[Any, ...]:
    return tuple(_contexts(app))


def api_routes(app: Any) -> tuple[Any, ...]:
    """Every endpoint of `app`, computed once (routes are fixed after start-up)."""
    return _cached(id(app), app)


def template_for(app: Any, method: str, path: str) -> str | None:
    """The route template (e.g. /api/v1/duty/plans/{plan_id}) matching a concrete request, or None."""
    for ctx in api_routes(app):
        if method in ctx.methods and ctx.path_regex.match(path):
            return str(ctx.path)
    return None
