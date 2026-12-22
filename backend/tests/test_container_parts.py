import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

import vision
from db import Provider, container_parts
from telegram_results import caption, preview_findings


def test_permanent_parts():
    assert len(container_parts) == 65
    assert all(p["km"] and p["group"] for p in container_parts.values())
    for code, row in container_parts.items():
        assert vision.PART_IDS["CONTAINER"][row["id"]] == code
    assert (
        vision.PART_IDS["CONTAINER"][27]
        == "CONTAINER_CONTAINER_IDENTIFICATION_MARKINGS"
    )
    assert vision.PART_IDS["CONTAINER"][46] == "CONTAINER_LOCKING_BAR_BRACKET"


def test_streamed_container_result(monkeypatch):
    url = "http://gateway.test/v1/chat/completions"
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", url)
    p = Provider(adapter="Compatible", endpoint=url, model="codex/gpt-6.3-astra")

    def respond(req):
        body = json.loads(req.content)
        assert body["stream"] and body["service_tier"] == "priority"
        raw = json.dumps(
            dict(
                screen="allow", v="CONTAINER",
                s="BL",
                c=[33, 46, 17],
                d=[[46, 2, "broken", [50, 200, 120, 80]], [17, 3, "bent", None]],
            )
        )
        data = "".join(
            "data: " + json.dumps({"choices": [{"delta": {"content": chunk}}]}) + "\n\n"
            for chunk in (raw[:20], raw[20:])
        )
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=data + "data: [DONE]\n\n",
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await vision.request(client, p, "test", "FAST", language="km")

    result = asyncio.run(run())
    assert result["visible_sides"] == ["REAR", "LEFT"]
    assert "ដំបូល" in result["missing_views"]
    assert [d["side"] for d in result["damages"]] == ["REAR", "LEFT"]
    photo = SimpleNamespace(result=result, telegram_language="km")
    assert "ជើងទ្រដងចាក់សោ" in caption(photo, "TEST")
    assert "ជើងទ្រដងចាក់សោ" in preview_findings(photo)["findings"][1]["part"]
    assert "ឆ្វេង" in preview_findings(photo)["findings"][0]["part"]
    assert result["damages"][1]["bounding_box"] is None


def test_conflicting_part_keeps_damage_for_review():
    result = dict(
        visible_sides=["LEFT"],
        quality_issues=[],
        damages=[
            dict(
                component_code="CONTAINER_LEFT_SIDE_PANEL",
                side="RIGHT",
                severity="MAJOR",
            )
        ],
    )
    vision.refine_container(result, True)
    assert result["quality_issues"]
    assert result["damages"][0]["component_code"] == "UNKNOWN"
    assert result["damages"][0]["severity"] == "MAJOR"


@pytest.mark.parametrize(
    "event",
    [
        '{"choices":[{"delta":{"content":"{}"}}]}',
        '{"choices":[{"finish_reason":"length"}]}',
        '{"error":"failed"}',
    ],
)
def test_incomplete_stream_is_never_a_result(event):
    with pytest.raises(ValueError):
        asyncio.run(
            vision.read_completion(
                httpx.Response(200, content="data: " + event + "\n\n")
            )
        )


def test_timing_breakdown_excludes_failed_and_repeated():
    from fast_metrics import samples

    lines = [
        "bot | telegram_upload inspection=1 mode=FAST start=100 queued=102",
        "worker | fast_start inspection=1 photos=1 worker=102",
        "worker | fast_ready inspection=1 outcome=ok provider_ms=3500 ready=106",
        "notifications | telegram_result inspection=1 method=sendPhoto sending=107 end=109",
    ]
    assert list(samples(reversed(lines))) == [("1", "ok", [2, 3.5, 4, 1, 2, 9])]
    assert not list(samples(lines + lines))
    assert not list(samples([s.replace("sendPhoto", "sendMessage") for s in lines]))


def test_driver_timing_breakdown():
    from fast_metrics import samples

    lines = [
        "telegram_upload inspection=34 mode=FAST start=100 queued=102",
        "fast_start inspection=34 photos=1 worker=102",
        "fast_ready inspection=34 outcome=ok provider_ms=3500 ready=106",
        "telegram_result inspection=34 method=sendPhoto sending=107 end=109",
        "telegram_driver_retry inspection=34 elapsed_ms=23",
        "telegram_driver inspection=34 send_ms=312 after_image_ms=30412 total_ms=39412",
    ]
    assert list(samples(reversed(lines))) == [
        ("34", "ok", [2, 3.5, 4, 1, 2, 9, 0.312, 30.412, 39.412])
    ]


def test_combined_timing():
    from fast_metrics import samples

    lines = [
        "telegram_upload inspection=36 mode=FAST start=100 queued=102",
        "fast_start inspection=36 photos=1 worker=102",
        "fast_ready inspection=36 outcome=ok provider_ms=3500 ready=106",
        "telegram_result inspection=36 method=sendPhoto combined=1 sending=107 end=109",
    ]
    assert list(samples(lines)) == [("36", "ok", [2, 3.5, 4, 1, 2, 9, None, None, 9])]
