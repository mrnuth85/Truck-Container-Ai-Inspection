import asyncio
from email.utils import formatdate
import json
import os
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from db import Photo, Provider
import vision


def exercise(monkeypatch, responses, rerun=False):
    endpoint = "http://gateway.test/v1/chat/completions"
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", endpoint)
    monkeypatch.setattr(vision, "prepare", lambda *_: "image")
    provider = Provider(
        name="test", model="cx/gpt-6.3-astra", adapter="Compatible", endpoint=endpoint
    )
    photo = Photo(id="test", sha="test", telegram_language="km", source="telegram")
    streams, sleeps = [], []

    def post(req):
        streams.append(json.loads(req.content)["stream"])
        return responses.pop(0)

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(post)) as client:
            return await vision.detect(
                client,
                photo,
                "FAST",
                [provider],
                bypass_cache=rerun,
                policy=SimpleNamespace(timeout=45, retries=2),
            )

    _, result, attempts = asyncio.run(run())
    return result, [a["outcome"] for a in attempts], streams, sleeps


def good():
    raw = json.dumps(
        dict(v="CONTAINER", s="L", c=[17], d=[[17, 2, "dent", [100, 100, 200, 200]]])
    )
    return httpx.Response(
        200, json={"choices": [{"message": {"content": raw}, "finish_reason": "stop"}]}
    )


def test_incomplete_stream_uses_validated_buffered_retry(monkeypatch):
    bad = httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content='data: {"choices":[{"finish_reason":"length"}]}\n\n',
    )
    result, outcomes, streams, waits = exercise(monkeypatch, [bad, good()])
    assert outcomes == ["Incomplete result", "ok"] and result["damages"]
    assert streams == [True, False] and waits == [5]


def test_429_without_hint_stops_within_fast_deadline(monkeypatch):
    result, outcomes, streams, waits = exercise(monkeypatch, [httpx.Response(429)])
    assert not result and outcomes == ["HTTP 429"] and streams == [True] and not waits


def test_manual_retry_and_retry_after(monkeypatch):
    result, outcomes, streams, waits = exercise(
        monkeypatch, [httpx.Response(429, headers={"Retry-After": "9"}), good()], True
    )
    assert (
        result
        and outcomes == ["HTTP 429", "ok"]
        and streams == [False, False]
        and waits == [9]
    )
    assert (
        28
        <= vision.retry_after(
            {"retry-after": formatdate(time.time() + 30, usegmt=True)}
        )
        <= 30
    )


@pytest.mark.skipif(not os.getenv("SV_TEST_REDIS_URL"), reason="needs isolated Redis")
def test_shared_gateway_cooldown(monkeypatch):
    monkeypatch.setenv("REDIS_URL", os.environ["SV_TEST_REDIS_URL"])
    provider = SimpleNamespace(id=uuid4().hex)
    assert asyncio.run(vision.cooldown(provider)) == 0
    assert asyncio.run(vision.cooldown(provider, 60)) > 55
    assert asyncio.run(vision.cooldown(provider, 2)) > 55
    assert asyncio.run(vision.cooldown(provider)) > 55
