"""Redis cache helpers. Everything is best-effort: a cache failure never breaks a request."""

import json
import logging
from collections.abc import Callable
from typing import Any

import redis

from app.core.config import settings

log = logging.getLogger(__name__)
_client_singleton: Any = None


def _client() -> Any:
    """Shared Redis client, or None when caching is disabled. Tests monkeypatch this."""
    global _client_singleton
    if not settings.cache_enabled:
        return None
    if _client_singleton is None:
        _client_singleton = redis.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
            decode_responses=True,
        )
    return _client_singleton


def cached_json(key: str, loader: Callable[[], Any], ttl_s: int = 3600) -> tuple[Any, bool]:
    """Return (value, from_cache). Loads and stores on miss; falls back to the loader on any Redis error."""
    c = _client()
    if c is not None:
        try:
            hit = c.get(key)
            if hit is not None:
                return json.loads(hit), True
        except (redis.RedisError, ValueError):
            log.warning("cache read failed", extra={"key": key})
    value = loader()
    if c is not None:
        try:
            c.setex(key, ttl_s, json.dumps(value))
        except (redis.RedisError, TypeError):
            log.warning("cache write failed", extra={"key": key})
    return value, False


def invalidate_prefix(prefix: str) -> int:
    """Delete cache keys starting with prefix (e.g. 'seat:', 'timetable:'). Returns keys deleted."""
    c = _client()
    if c is None:
        return 0
    try:
        keys = list(c.scan_iter(match=f"{prefix}*", count=500))
        return int(c.delete(*keys)) if keys else 0
    except redis.RedisError:
        log.warning("cache invalidation skipped", extra={"prefix": prefix})
        return 0
