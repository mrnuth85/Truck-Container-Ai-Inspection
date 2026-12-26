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


def exercise(monkeypatch, responses, rerun=False, model='cx/gpt-6.3-astra', mode='FAST'):
    endpoint = "http://gateway.test/v1/chat/completions"
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", endpoint)
    monkeypatch.setattr(vision, "prepare", lambda *_: "image")
    provider = Provider(
        name="test", model=model, adapter="Compatible", endpoint=endpoint
    )
    photo = Photo(id="test", sha="test", telegram_language="km", source="telegram")
    streams, sleeps = [], []

    def post(req):
        streams.append(json.loads(req.content).get("stream"))
        return responses.pop(0)

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(post)) as client:
            return await vision.detect(
                client,
                photo,
                mode,
                [provider],
                bypass_cache=rerun,
                policy=SimpleNamespace(timeout=45, retries=2),
            )

    _, result, attempts = asyncio.run(run())
    return result, [a["outcome"] for a in attempts], streams, sleeps


def good():
    raw = json.dumps(
        dict(screen="allow", v="CONTAINER", s="L", c=[17], d=[[17, 2, "dent", [100, 100, 200, 200]]])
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


def test_stream_failure_followed_by_429_without_hint(monkeypatch):
    bad = httpx.Response(200, headers={"content-type": "text/event-stream"},
                         content='data: {"error":"gateway failed"}\n\n')
    result, outcomes, streams, waits = exercise(monkeypatch, [bad, httpx.Response(429), good()])
    assert result and outcomes == ["Gateway stream failed", "HTTP 429", "ok"]
    assert streams == [True, False, False] and waits == [5, 60]


@pytest.mark.parametrize("mode", ["FAST", "STANDARD", "ADVANCED"])
@pytest.mark.parametrize("throttle", ["http", "json", "stream"])
def test_model_independent_cooldown(monkeypatch, mode, throttle):
    error = {"error": {"code": "rate_limit_exceeded"}}
    headers = {"retry-after": "55"}
    if throttle == "stream":
        bad = httpx.Response(200, headers=dict(headers, **{"content-type": "text/event-stream"}),
                             content="data: " + json.dumps(error) + "\n\n")
    else:
        bad = httpx.Response(429 if throttle == "http" else 200, headers=headers, json=error)
    data = dict(screen="allow", vehicle_type="TRUCK", components=[], damages=[])
    ok = httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(data)}}]})
    result, outcomes, streams, waits = exercise(monkeypatch, [bad, ok], model="other-vision", mode=mode)
    assert result and outcomes == ["HTTP 429", "ok"]
    assert waits == [55] and streams == [None, False]


def test_long_cooldown_does_not_retry_early(monkeypatch):
    bad = httpx.Response(429, headers={"Retry-After": "300"})
    result, outcomes, streams, waits = exercise(monkeypatch, [bad, good()])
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


@pytest.mark.parametrize("response", [
    httpx.Response(400, json={"error": {"code": "content_policy_violation"}}),
    httpx.Response(200, json={"choices": [{"message": {"refusal": "refused"}}]}),
    httpx.Response(200, headers={"content-type": "text/event-stream"},
                   content='data: {"choices":[{"finish_reason":"content_filter"}]}\n\n'),
    httpx.Response(200, json={"choices": [{"message": {"content": '{"screen":"allow","v":"UNKNOWN","c":[],"d":[]}'}}]}),
])
def test_screening_refusal_is_terminal(monkeypatch, response):
    result, outcomes, streams, waits = exercise(monkeypatch, [response, good()])
    assert result is None and outcomes == ["UnverifiedPhoto"]
    assert streams == [True] and not waits


@pytest.mark.parametrize("mode", ["FAST", "STANDARD", "ADVANCED"])
def test_screening_all_modes_including_second_pass(monkeypatch, mode):
    monkeypatch.setattr(vision, "prepare", lambda *_: "image")
    provider = Provider(name="test", model="vision", adapter="Compatible",
                        endpoint="https://api.openai.com/v1/test")
    photo = Photo(id="test", sha="test", telegram_language="km", source="telegram")
    responses = [dict(screen="inappropriate")]
    if mode == "ADVANCED":
        responses.insert(0, dict(screen="allow", vehicle_type="TRUCK",
                                 quality_issues=["unclear"], components=[], damages=[]))

    def post(req):
        prompt = json.loads(req.content)["messages"][0]["content"][0]["text"]
        assert "inappropriate" in prompt and "unrelated" in prompt
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content=json.dumps(responses.pop(0))))]))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(post)) as client:
            return await vision.detect(client, photo, mode, [provider, provider], bypass_cache=True,
                                       policy=SimpleNamespace(timeout=45, retries=2))

    _, result, attempts = asyncio.run(run())
    assert not responses and result is None
    assert attempts[-1]["outcome"] == "InappropriatePhoto"
    assert len(attempts) == (2 if mode == "ADVANCED" else 1)


def test_cropped_container_fitting_with_unknown_view(monkeypatch):
    raw = dict(screen="allow", v="CONTAINER", s="?", c=[15],
               d=[[15, 2, "rust", [55, 5, 860, 180]]])
    reply = httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(raw)}}]})
    result, outcomes, _, _ = exercise(monkeypatch, [reply])
    assert outcomes == ["ok"] and result["telegram_screen"] == "allow"
    assert result["damages"][0]["component_code"] == "CONTAINER_CORNER_CASTINGS"


@pytest.mark.parametrize("value, detail", [
    ({"screen": "uncertain"}, "uncertain_subject"),
    ({"v": "CONTAINER"}, "missing_verdict"),
    ({"screen": "allow", "v": "UNKNOWN"}, "invalid_type"),
])
def test_screening_diagnostics(monkeypatch, capsys, value, detail):
    reply = httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(value)}}]})
    result, outcomes, _, _ = exercise(monkeypatch, [reply])
    assert result is None and outcomes == ["UnverifiedPhoto"]
    assert "detail=" + detail in capsys.readouterr().out


def compact_reply(raw):
    return httpx.Response(200, json={"choices": [{"message": {"content": raw}}]})


def test_corner_casting_missing_outer_array_bracket(monkeypatch):
    raw = '{"screen":"allow","v":"CONTAINER","s":"?","c":[14,15],"d":[[15,2,"rust",[23,0,918,181]],[14,2,"scratch",[519,257,101,400]]}'
    result, outcomes, streams, waits = exercise(monkeypatch, [compact_reply(raw)])
    assert outcomes == ["ok"] and streams == [True] and not waits
    assert result["telegram_screen"] == "allow" and len(result["damages"]) == 2
    assert result["damages"][0]["bounding_box"] == [0.023, 0, 0.918, 0.181]
    assert result["damages"][0]["damage_type"] == "ស្នាមច្រេះ"
    for verdict in ("unrelated", "inappropriate", "uncertain"):
        result, outcomes, _, _ = exercise(monkeypatch, [compact_reply(raw.replace("allow", verdict))])
        assert not result and len(outcomes) == 1 and outcomes[0] in vision.screening.WARNINGS


@pytest.mark.parametrize("raw", [
    '{"screen":"allow","v":"TRUCK","d":[[1,2,"rust",[0,0,100,100]]',
    '{"screen":"allow","v":"TRUCK","d":[[1,2,"rust",[0,0,100,100]}',
    '{"screen":"inappropriate","screen":"allow","v":"TRUCK","d":[]}',
    '{"screen":"allow","v":"TRUCK","d":[],"extra":[[1,2,3,4]}',
])
def test_unsafe_or_truncated_json_never_repaired(raw):
    with pytest.raises(vision.GatewayResultError):
        vision.parse_model_json(raw, compact=True)


def test_bad_json_retries_as_provider_error(monkeypatch):
    bad = compact_reply('{"screen":')
    result, outcomes, streams, _ = exercise(monkeypatch, [bad, good()])
    assert result and outcomes == ["Invalid model JSON", "ok"] and streams == [True, False]
