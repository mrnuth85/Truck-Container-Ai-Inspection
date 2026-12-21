import time
from redis.asyncio import Redis
from db import env

# Reserve both counters atomically, including retries. Redis failure blocks capped requests.
RESERVE = """
local requests=tonumber(redis.call('GET',KEYS[1]) or '0')
local spent=tonumber(redis.call('GET',KEYS[2]) or '0')
local rpm=tonumber(ARGV[1])
local budget=tonumber(ARGV[2])
local estimate=tonumber(ARGV[3])
if rpm>0 and requests>=rpm then return 1 end
if budget>0 and spent+estimate>budget then return 2 end
redis.call('INCR',KEYS[1])
redis.call('EXPIRE',KEYS[1],120)
redis.call('INCRBY',KEYS[2],estimate)
redis.call('EXPIRE',KEYS[2],172800)
return 0
"""


class RateLimit(Exception):
    pass


class DailyBudget(Exception):
    pass


async def reserve(provider):
    if not provider.daily_micro_usd and not provider.requests_per_minute:
        return
    if provider.daily_micro_usd and not provider.estimated_micros:
        raise DailyBudget()
    stamp = int(time.time())
    prefix = f"sv:quota:{provider.id}:"
    async with Redis.from_url(
        env["REDIS_URL"], socket_timeout=2, socket_connect_timeout=2
    ) as redis:
        result = await redis.eval(
            RESERVE,
            2,
            prefix + "minute:" + str(stamp // 60),
            prefix + "day:" + str(stamp // 86400),
            provider.requests_per_minute or 0,
            provider.daily_micro_usd or 0,
            provider.estimated_micros or 0,
        )
    if result == 1:
        raise RateLimit()
    if result == 2:
        raise DailyBudget()


def tokens(body):
    u = body.get("usage") or body.get("usageMetadata") or {}
    if not isinstance(u, dict):
        return {}
    found = {}
    for field, values in [
        (
            "input_tokens",
            [
                u.get("prompt_tokens"),
                u.get("input_tokens"),
                u.get("promptTokenCount"),
                body.get("prompt_eval_count"),
            ],
        ),
        (
            "output_tokens",
            [
                u.get("completion_tokens"),
                u.get("output_tokens"),
                u.get("candidatesTokenCount"),
                body.get("eval_count"),
            ],
        ),
    ]:
        for value in values:
            if type(value) is int and 0 <= value < 10**12:
                found[field] = value
                break
    return found
