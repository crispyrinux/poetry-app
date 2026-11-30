from __future__ import annotations

import json
import logging
from typing import Any
import redis
from .config import get_env
from .observability import CACHE_OPERATIONS

logger = logging.getLogger(__name__)


def get_redis_client() -> redis.Redis:
    return redis.Redis.from_url(
        get_env("REDIS_URL", "redis://redis:6379/0"),
        decode_responses=True,
        socket_connect_timeout=1.5,
        socket_timeout=1.5,
        health_check_interval=30,
    )


def cache_get(client: redis.Redis, key: str) -> Any | None:
    namespace = key.split(":", 1)[0]
    try:
        value = client.get(key)
        CACHE_OPERATIONS.labels(namespace=namespace, result="hit" if value else "miss").inc()
        return json.loads(value) if value else None
    except (redis.RedisError, json.JSONDecodeError):
        CACHE_OPERATIONS.labels(namespace=namespace, result="error").inc()
        logger.warning("Cache read gagal untuk key %s; lanjut ke database.", key, exc_info=True)
        return None


def cache_set(client: redis.Redis, key: str, value: Any, ttl: int = 60) -> None:
    namespace = key.split(":", 1)[0]
    try:
        client.setex(key, ttl, json.dumps(value, ensure_ascii=False, default=str))
        CACHE_OPERATIONS.labels(namespace=namespace, result="set").inc()
    except redis.RedisError:
        CACHE_OPERATIONS.labels(namespace=namespace, result="error").inc()
        logger.warning("Cache write gagal untuk key %s.", key, exc_info=True)


def cache_delete_pattern(client: redis.Redis, pattern: str) -> None:
    try:
        batch: list[str] = []
        for key in client.scan_iter(match=pattern, count=200):
            batch.append(key)
            if len(batch) >= 200:
                client.unlink(*batch)
                batch.clear()
        if batch:
            client.unlink(*batch)
    except redis.RedisError:
        logger.warning("Cache invalidation gagal untuk pola %s.", pattern, exc_info=True)
