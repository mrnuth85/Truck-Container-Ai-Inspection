import base64
import io
from types import SimpleNamespace

from PIL import Image, ImageOps

import vision


def test_fast_compression_preserves_provider_pixels(monkeypatch, tmp_path):
    monkeypatch.setattr(vision, "storage", tmp_path)
    monkeypatch.setenv("AI_FAST_MAX_IMAGE_SIZE", "1280")
    photo = SimpleNamespace(id="test.jpg")
    scene = Image.new("RGB", (1600, 900), "#364768")
    scene.paste("#df7341", (201, 52, 1172, 817))
    exif = Image.Exif()
    exif[274] = 6
    scene.save(tmp_path / photo.id, exif=exif)
    with Image.open(tmp_path / photo.id) as source:
        prior = ImageOps.exif_transpose(source)
        prior.thumbnail((1280, 1280))
        baseline = io.BytesIO()
        prior.convert("RGB").save(baseline, "JPEG", quality=88)
    optimized = base64.b64decode(vision.prepare(photo, "FAST"))
    assert len(optimized) < baseline.tell()
    with Image.open(baseline) as old, Image.open(io.BytesIO(optimized)) as new:
        assert new.size == old.size == (720, 1280)
        assert new.tobytes() == old.tobytes()


def test_reply_warmup_is_anonymous_and_bounded(monkeypatch):
    import httpx
    import telegram_results as tg
    from unittest.mock import Mock

    get = Mock(side_effect=httpx.ConnectError("offline"))
    monkeypatch.setattr(tg.telegram_client(), "get", get)
    monkeypatch.setattr(tg, "_warm_until", 0)
    tg.warm_connection()
    tg.warm_connection()
    get.assert_called_once_with(
        "https://api.telegram.org/", follow_redirects=False, timeout=2
    )


def test_warmup_only_after_telegram_fast_dispatch(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import jobs, workflow

    enqueue = Mock()
    warm = Mock(side_effect=ConnectionError)
    monkeypatch.setattr(jobs.analyze, "apply_async", enqueue)
    monkeypatch.setattr(jobs.prepare_reply, "apply_async", warm)
    for source, mode in [
        ("web", "FAST"),
        ("telegram", "STANDARD"),
        ("telegram", "FAST"),
    ]:
        workflow.dispatch(SimpleNamespace(id=1, run="x", source=source, mode=mode))
    assert enqueue.call_count == 3
    warm.assert_called_once_with(expires=3, retry=False)


def test_priority_request_scope_and_confirmation(monkeypatch, capsys):
    import asyncio
    import json
    import httpx
    from db import Provider

    gateway = "http://45.201.196.19:3003/v1/chat/completions"
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", gateway)
    model = "codex/gpt-6.3-astra"
    other = "https://api.openai.com/v1/chat/completions"

    async def run():
        for mode, name, url, language, priority, tier in [
            ("FAST", model, gateway, "km", True, "priority"),
            ("FAST", model, gateway, None, True, None),
            ("STANDARD", model, gateway, "km", False, None),
            ("ADVANCED", model, gateway, "km", False, None),
            ("FAST", model + "-medium", gateway, "km", False, None),
            ("FAST", model, other, "km", False, None),
        ]:
            provider = Provider(adapter="Compatible", model=name, endpoint=url)

            def respond(req):
                body = json.loads(req.content)
                if priority:
                    assert body["service_tier"] == "priority"
                else:
                    assert "service_tier" not in body
                value = dict(screen="allow", vehicle_type="TRUCK", components=[], damages=[])
                return httpx.Response(
                    200,
                    json=dict(
                        service_tier=tier,
                        choices=[dict(message=dict(content=json.dumps(value)))],
                    ),
                )

            async with httpx.AsyncClient(
                transport=httpx.MockTransport(respond)
            ) as client:
                await vision.request(client, provider, "mock", mode, language=language)

    asyncio.run(run())
    assert [
        line.split(" headers_ms=")[0] for line in capsys.readouterr().out.splitlines()
    ] == [
        "astra_fast requested=priority reported=priority",
        "astra_fast requested=priority reported=unconfirmed",
    ]


def test_gateway_metadata_is_allowlisted():
    import httpx

    headers = httpx.Headers(
        {
            "X-OmniRoute-Latency-Ms": "15242",
            "X-OmniRoute-Routing-Wait-Ms": "100",
            "X-OmniRoute-Fallback-Attempts": "1",
            "X-OmniRoute-Account-Fallbacks": "redact me",
            "X-OmniRoute-Same-Account-Retries": "0",
            "X-Service-Tier": "default",
        }
    )
    value = {
        "service_tier": "fast",
        "usage": {"completion_tokens_details": {"reasoning_tokens": 23}},
    }
    assert vision.gateway_metrics(value, headers) == dict(
        reported="fast",
        gateway_ms="15242",
        routing_wait_ms="100",
        fallbacks="1",
        retries="0",
        reasoning_tokens=23,
    )
    assert vision.gateway_metrics({}, headers)["reported"] == "default"
    assert vision.gateway_metrics({"service_tier": "untrusted data"}, {}) == {
        "reported": "unrecognized"
    }
