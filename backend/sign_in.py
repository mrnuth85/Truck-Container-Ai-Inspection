"""Shared sign-in policy for the dashboard and the versioned API."""

import ipaddress
import socket
import secrets
from fastapi import HTTPException

from db import digest, env

SESSION_SECONDS = 8 * 3600
COOKIE_SECONDS = 365 * 86400
WINDOW = 300

# Reserve space before password verification. A successful request releases only
# its own reservation, never a concurrent failure. Rejections do not extend it.
RESERVE = """
local now = tonumber(redis.call('TIME')[1])
local cutoff = now - tonumber(ARGV[1])
local wait = 0
for i, key in ipairs(KEYS) do
    redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
    if redis.call('ZCARD', key) >= tonumber(ARGV[i + 2]) then
        local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
        wait = math.max(wait, tonumber(oldest[2]) - cutoff)
    end
end
if wait > 0 then return wait end
for _, key in ipairs(KEYS) do
    redis.call('ZADD', key, now, ARGV[2])
    redis.call('EXPIRE', key, ARGV[1])
end
return 0
"""


def client_address(req):
    peer = req.client.host if req.client else "unknown"
    proxy = env.get("LOGIN_PROXY_HOST")
    forwarded = req.headers.get("x-forwarded-for")
    if proxy and forwarded:
        try:
            # The bundled nginx overwrites this header with its remote address.
            if peer in {entry[4][0] for entry in socket.getaddrinfo(proxy, None)}:
                return str(ipaddress.ip_address(forwarded))
        except (OSError, ValueError):
            pass
    return peer


def reserve(cache, email, req):
    keys = (
        "sv:auth:email:" + digest(email),
        "sv:auth:ip:" + digest(client_address(req)),
    )
    attempt = secrets.token_hex(16)
    wait = cache.eval(RESERVE, 2, *keys, WINDOW, attempt, 8, 60)
    if wait:
        raise HTTPException(
            429, "Too many sign-in attempts.", headers={"Retry-After": str(wait)}
        )
    return keys, attempt


def release(cache, reservation):
    keys, attempt = reservation
    with cache.pipeline() as pipeline:
        for key in keys:
            pipeline.zrem(key, attempt)
        pipeline.execute()


def set_cookie(res, token, remember):
    res.set_cookie(
        "sv",
        token,
        max_age=COOKIE_SECONDS if remember else SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        secure=env.get("APP_ENV") == "production",
    )
