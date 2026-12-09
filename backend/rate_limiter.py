# ─────────────────────────────────────────────────────────────
# rate_limiter.py
# Per-IP rate limiting using Redis.
# Survives server restarts and works across multiple instances.
# Fails open: if Redis is unavailable, requests are allowed and a
# warning is logged, so a Redis problem never takes down /plan.
# ─────────────────────────────────────────────────────────────

import os
import time
import logging
import redis.asyncio as aioredis
from fastapi import Request, HTTPException

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────

MAX_REQUESTS_PER_DAY = 20
WINDOW_SECONDS = 86400  # 24 hours


def _unlimited(ip: str) -> dict:
    """Default usage object returned when Redis is unavailable."""
    return {
        "ip": ip,
        "requests_used": 0,
        "requests_remaining": MAX_REQUESTS_PER_DAY,
        "limit": MAX_REQUESTS_PER_DAY,
        "window": "24 hours",
    }


# ── Redis client ──────────────────────────────────────────────

# `or` (not a get() default) so an empty variable also falls back.
# strip() removes stray whitespace/quotes from a mis-pasted value.
REDIS_URL = (
    (os.environ.get("REDIS_URL") or "redis://localhost:6379")
    .strip()
    .strip('"')
    .strip("'")
)

redis_kwargs = {"decode_responses": True}
if REDIS_URL.startswith("rediss://"):
    # TLS URL: skip cert verification for Railway's internal cert.
    # (Passing ssl_cert_reqs with a plain redis:// URL raises a TypeError.)
    redis_kwargs["ssl_cert_reqs"] = "none"

try:
    redis_client = aioredis.from_url(REDIS_URL, **redis_kwargs)
except Exception as e:
    # Bad URL etc. -- don't crash the app at import time
    logger.error(f"Could not create Redis client, rate limiting disabled: {e}")
    redis_client = None


# ── Helpers ───────────────────────────────────────────────────

def get_client_ip(request: Request) -> str:
    """Extract real IP — handles proxies and load balancers."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host


def _rate_limit_key(ip: str) -> str:
    """Redis key for this IP's request log."""
    return f"rate_limit:{ip}"


# ── Core limiter ──────────────────────────────────────────────

async def check_rate_limit(ip: str) -> dict:
    """
    Checks and records a request for the given IP.
    Raises HTTP 429 if the daily limit is exceeded.
    Uses a Redis sorted set — timestamps are scores,
    so expiry is a simple range delete.
    If Redis is unavailable, fails open (allows the request).
    """
    if redis_client is None:
        return _unlimited(ip)

    try:
        key = _rate_limit_key(ip)
        now = time.time()
        window_start = now - WINDOW_SECONDS

        pipe = redis_client.pipeline()

        # Remove timestamps older than the window
        pipe.zremrangebyscore(key, "-inf", window_start)
        # Count remaining requests in window
        pipe.zcard(key)
        # Add current request timestamp
        pipe.zadd(key, {str(now): now})
        # Set key expiry to window size so Redis auto-cleans
        pipe.expire(key, WINDOW_SECONDS)

        results = await pipe.execute()
        count_before = results[1]  # count before adding current request

        if count_before >= MAX_REQUESTS_PER_DAY:
            # Find oldest request to calculate retry time
            oldest = await redis_client.zrange(key, 0, 0, withscores=True)
            retry_after = (
                int(oldest[0][1] + WINDOW_SECONDS - now) if oldest else WINDOW_SECONDS
            )

            raise HTTPException(
                status_code=429,
                detail={
                    "error": "Rate limit exceeded",
                    "limit": MAX_REQUESTS_PER_DAY,
                    "window": "24 hours",
                    "retry_after_seconds": retry_after,
                    "message": (
                        f"You have used all {MAX_REQUESTS_PER_DAY} plan requests for today. "
                        f"Try again in {retry_after // 3600}h {(retry_after % 3600) // 60}m."
                    ),
                },
            )

        return {
            "ip": ip,
            "requests_used": count_before + 1,
            "requests_remaining": MAX_REQUESTS_PER_DAY - count_before - 1,
            "limit": MAX_REQUESTS_PER_DAY,
            "window": "24 hours",
        }

    except HTTPException:
        raise  # real 429s still go through
    except Exception as e:
        logger.warning(f"Rate limiter unavailable, allowing request: {e}")
        return _unlimited(ip)


async def get_rate_limit_status(ip: str) -> dict:
    """Check current usage without consuming a request."""
    if redis_client is None:
        return _unlimited(ip)

    try:
        key = _rate_limit_key(ip)
        now = time.time()
        window_start = now - WINDOW_SECONDS

        await redis_client.zremrangebyscore(key, "-inf", window_start)
        count = await redis_client.zcard(key)

        return {
            "ip": ip,
            "requests_used": count,
            "requests_remaining": max(0, MAX_REQUESTS_PER_DAY - count),
            "limit": MAX_REQUESTS_PER_DAY,
            "window": "24 hours",
        }
    except Exception as e:
        logger.warning(f"Rate limiter status unavailable: {e}")
        return _unlimited(ip)


async def ping_redis() -> bool:
    """Used by the startup check and the /health endpoint."""
    if redis_client is None:
        return False
    try:
        await redis_client.ping()
        return True
    except Exception as e:
        logger.warning(f"Redis ping failed: {e}")
        return False