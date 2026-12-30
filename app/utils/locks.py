from __future__ import annotations

from contextlib import contextmanager

from flask import current_app

from app.utils.errors import ApiError


@contextmanager
def redis_lock(name: str, timeout: int = 30, blocking_timeout: int = 5):
    """基于 Redis 的互斥锁；未配置 Redis 或 Redis 不可用时降级为直接执行。"""
    url = (current_app.config.get("REDIS_URL") or "").strip()
    if not url:
        yield
        return

    import redis

    client = redis.Redis.from_url(url)
    lock = client.lock(
        f"bilin:lock:{name}", timeout=timeout, blocking_timeout=blocking_timeout
    )
    try:
        acquired = lock.acquire()
    except redis.exceptions.RedisError:
        current_app.logger.warning("Redis 不可用，跳过互斥锁：%s", name)
        yield
        return

    if not acquired:
        raise ApiError(503, "操作繁忙，请稍后重试")
    try:
        yield
    finally:
        try:
            lock.release()
        except redis.exceptions.RedisError:
            current_app.logger.warning("互斥锁释放失败：%s", name)
