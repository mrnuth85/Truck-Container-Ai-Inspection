import io
import asyncio
from fastapi.testclient import TestClient
from PIL import Image
from db import Session, User, Inspection, passwords, Base, engine, Provider
import main
import workflow
import pipeline
import vision
import pytest


@pytest.fixture
def client(monkeypatch):
    assert engine.dialect.name == "sqlite"
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(workflow, "dispatch", lambda item: None)
    monkeypatch.setattr(main, "dispatch", lambda item: None)
    monkeypatch.setattr(main.cache, "eval", lambda *args: 0)
    from unittest.mock import MagicMock
    monkeypatch.setattr(main.cache, "pipeline", MagicMock())
    monkeypatch.setattr(main.cache, "ping", lambda: True)
    with Session.begin() as db:
        db.add(
            User(
                email="admin@example.org",
                password=passwords.hash("test-only-long"),
                role="admin",
            )
        )
    return sign("admin")


def sign(name):
    c = TestClient(main.app)
    assert (
        c.post(
            "/api/login",
            json=dict(email=name + "@example.org", password="test-only-long"),
        ).status_code
        == 200
    )
    c.headers["x-csrf"] = c.get("/api/me").json()["csrf"]
    return c


def upload(c):
    b = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(b, "JPEG")
    f = ("files", ("a.jpg", b.getvalue(), "image/jpeg"))
    response = c.post("/api/inspections", files=[f, f])
    assert response.status_code == 200, response.text
    return response.json()["id"]


def run(i):
    with Session() as db:
        token = db.get(Inspection, i).run
    asyncio.run(pipeline.process(i, token))


def test_failure_and_auth(client):
    assert client.get("/api/health").is_success
    assert client.post("/api/logout", headers={"x-csrf": "bad"}).status_code == 403
    assert (
        client.post("/api/inspections", files={"files": ("x.jpg", b"bad")}).status_code
        == 422
    )
    i = upload(client)
    run(i)
    path = f"/api/inspections/{i}"
    r = client.get(path).json()
    assert r["status"] == "FAILED" and len(r["photos"]) == 1
    assert client.post(path + "/status", json={"status": "APPROVED"}).status_code == 409
    assert client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    ).is_success
    driver = sign("driver")
    assert driver.get(path).status_code == 404
    assert driver.get("/api/photos/" + r["photos"][0]["id"]).status_code == 404
    assert driver.get("/api/providers").status_code == 403
    assert driver.get("/api/inspections").json()["items"] == []
    assert client.post("/api/logout").is_success
    assert client.get("/api/me").status_code == 401


def test_workflow(client, monkeypatch):
    config = dict(
        name="test",
        adapter="OpenAI",
        key="private-test",
        endpoint="https://api.openai.com/v1/chat/completions",
        model="test",
    )
    assert client.post("/api/providers", json=config).is_success
    assert "private-test" not in client.get("/api/providers").text
    with Session() as db:
        assert "private-test" not in db.get(Provider, 1).secret
    i = upload(client)

    async def answer(*args, **kwargs):
        return dict(
            vehicle_type="TRUCK",
            components=[],
            damages=[
                dict(
                    component_code="TRUCK_HOOD",
                    description="Test",
                    damage_type="Dent",
                    severity="MINOR",
                    bounding_box=[0, 0, 0.5, 0.5],
                    verified=False,
                )
            ],
        )

    monkeypatch.setattr(vision, "request", answer)
    run(i)
    path = f"/api/inspections/{i}"
    data = client.get(path).json()
    assert data["status"] == "AI_COMPLETED"
    photo = data["photos"][0]
    url = "/api/photos/" + photo["id"]
    assert client.get(url + "?crop=0").is_success

    def change(status):
        return client.post(path + "/status", json=dict(status=status))

    assert change("PENDING_REVIEW").is_success
    assert change("UNDER_REVIEW").is_success
    assert change("APPROVED").status_code == 409
    assert client.put(url + "/findings", json=photo["result"]["damages"]).is_success
    for status in [
        "APPROVED",
        "REPAIR_REQUIRED",
        "REPAIR_IN_PROGRESS",
        "REPAIR_VERIFIED",
        "CLOSED",
    ]:
        assert change(status).is_success
    assert client.get(path + "/export?format=xlsx").content.startswith(b"PK")
    assert b"TRUCK_HOOD" in client.get(path + "/export?format=csv").content
    token = client.post(path + "/share").json()["url"].split("=")[-1]
    guest = TestClient(main.app, headers={"x-report": token})
    assert guest.get("/api/shared").is_success and guest.get(url).is_success
    assert client.delete(path + "/share").is_success
    assert guest.get(url).status_code == 404


def test_validation():
    with pytest.raises(ValueError):
        vision.check_url("https://127.0.0.1/admin")
    with pytest.raises(ValueError):
        vision.Finding(
            component_code="UNKNOWN",
            damage_type="Test",
            description="Test",
            severity="MINOR",
            bounding_box=[0, 0.8, 0.2, 0.3],
        )


@pytest.mark.parametrize(
    "adapter",
    [
        "Gemini",
        "Ollama",
        "Azure",
        "OpenAI",
        "OpenRouter",
        "Anthropic",
        "Compatible",
        "Custom",
    ],
)
def test_adapter(adapter):
    import json
    import httpx

    value = json.dumps(dict(vehicle_type="TRUCK", components=[], damages=[]))

    def respond(request):
        assert b"image-content" in request.content
        return httpx.Response(
            200,
            json={
                "Gemini": {"candidates": [{"content": {"parts": [{"text": value}]}}]},
                "Anthropic": {"content": [{"text": value}]},
                "Ollama": {"response": value},
                "Custom": {"output": value},
            }.get(adapter, {"choices": [{"message": {"content": value}}]}),
        )

    async def check():
        p = Provider(
            name="primary",
            adapter=adapter,
            model="vision",
            endpoint="https://api.openai.com/v1/test",
            mapping={"result": "output"},
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            return await vision.request(c, p, "image-content", "FAST")

    assert asyncio.run(check())["vehicle_type"] == "TRUCK"


def test_fallback(client, monkeypatch):
    assert client.put("/api/settings", json={"fallback": True, "retries": 0}).is_success
    for i in [1, 2]:
        assert client.post(
            "/api/providers",
            json=dict(
                name=str(i),
                priority=i,
                adapter="OpenAI",
                endpoint="https://api.openai.com/v1/chat/completions",
                model="test",
            ),
        ).is_success

    async def answer(c, p, image, mode, **kwargs):
        if p.priority == 1:
            raise ValueError()
        return dict(vehicle_type="TRAILER", components=[], damages=[])

    monkeypatch.setattr(vision, "request", answer)
    i = upload(client)
    run(i)
    assert (
        client.get("/api/inspections/" + str(i)).json()["photos"][0]["provider"] == "2"
    )
    assert len(client.get("/api/metrics").json()) == 2


def test_vehicle_and_role(client):
    vehicle = client.post(
        "/api/vehicles", json={"kind": "TRUCK", "number": "ABC 123", "department": "SV"}
    ).json()
    assert (
        client.post(
            "/api/vehicles", json={"kind": "TRUCK", "number": "abc 123"}
        ).status_code
        == 409
    )
    i = upload(client)
    run(i)
    path = "/api/inspections/" + str(i)
    assert client.put(path + "/vehicle?vehicle=" + str(vehicle["id"])).is_success
    assert client.get(path).json()["number"] == "ABC 123"
    assert client.post(
        "/api/users",
        json=dict(
            email="viewer@example.org",
            password="test-only-long",
            role="viewer",
            department="other",
        ),
    ).is_success
    assert sign("viewer").get(path).status_code == 404


def test_progress_scope_and_replay(client):
    import progress
    from db import digest

    i = upload(client)
    with Session() as db:
        assert (
            db.execute(progress.query(i, digest(client.cookies["sv"]))).first()[0]
            == "AI_QUEUED"
        )
        old = db.get(Inspection, i).run
    run(i)
    path = "/api/inspections/" + str(i)
    assert client.post(path + "/status", json={"status": "SUBMITTED"}).is_success
    asyncio.run(pipeline.process(i, old))
    assert client.get(path).json()["status"] == "AI_QUEUED"
    assert client.post(path + "/status", json={"status": "CANCELLED"}).is_success
    run(i)
    assert client.get(path).json()["status"] == "CANCELLED"


def test_migrate():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    assert engine.dialect.name == "sqlite"
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    assert set(Base.metadata.tables) <= set(inspect(engine).get_table_names())


def test_cache(client, monkeypatch):
    from db import Photo

    class Cache:
        value = None

        def from_url(*args, **kwargs):
            return Cache()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, key):
            return Cache.value

        async def setex(self, key, seconds, value):
            Cache.value = value

    calls = []

    async def request(*a, **kw):
        calls.append(1)
        return dict(vehicle_type="TRUCK", components=[], damages=[])

    monkeypatch.setenv("AI_CACHE_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setattr(vision, "Redis", Cache)
    monkeypatch.setattr(vision, "request", request)
    i = upload(client)
    with Session() as db:
        photo = db.query(Photo).filter_by(inspection=i).one()
    p = Provider(name="test", model="test")
    from unittest.mock import Mock

    prepare = Mock(wraps=vision.prepare)
    monkeypatch.setattr(vision, "prepare", prepare)
    for bypass in [False, False, True]:
        asyncio.run(vision.detect(None, photo, "FAST", [p], bypass))
    assert len(calls) == 2 and b"TRUCK" not in Cache.value
    assert prepare.call_count == 2


def test_policy_routing(client):
    from routing import route, settings
    from db import Attempt

    for i in [1, 2]:
        assert client.post(
            "/api/providers",
            json=dict(
                name=str(i),
                priority=i,
                quality=20 * i,
                estimated_micros=100 - i,
                adapter="OpenAI",
                endpoint="https://api.openai.com/v1/chat/completions",
                model="test",
            ),
        ).is_success
    with Session.begin() as db:
        assert [p.name for p in route(db, "FAST", settings(db))] == ["1"]
        for strategy in ["cost", "quality"]:
            assert client.put("/api/settings", json={"strategy": strategy}).is_success
            db.expire_all()
            assert [p.name for p in route(db, "FAST", settings(db))] == ["2"]
        for _ in range(3):
            db.add(
                Attempt(provider="2", model="test", outcome="HTTP 429", duration_ms=10)
            )
        db.flush()
        assert [p.name for p in route(db, "FAST", settings(db))] == ["1"]
        db.query(Provider).filter_by(name="1").one().enabled = False
        db.flush()
        assert [p.name for p in route(db, "FAST", settings(db))] == ["2"]


def test_mysql_schema():
    from sqlalchemy.dialects import mysql
    from sqlalchemy.schema import CreateTable

    for table in Base.metadata.sorted_tables:
        assert "CREATE TABLE" in str(
            CreateTable(table).compile(dialect=mysql.dialect())
        )


def test_schema_matches_migration():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic.config import Config
    from alembic import command
    from sqlalchemy import text

    assert engine.dialect.name == "sqlite"
    Base.metadata.drop_all(engine)
    with engine.begin() as db:
        db.execute(text("DROP TABLE IF EXISTS alembic_version"))
    command.upgrade(Config("alembic.ini"), "head")
    with engine.connect() as db:
        assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []


def test_pdf_report(client, monkeypatch):
    import pdf_export
    from db import storage
    from pypdf import PdfReader

    i = upload(client)
    run(i)
    monkeypatch.setattr(main, "send_export", pdf_export.generate)
    job = client.post(f"/api/inspections/{i}/pdf").json()
    path = "/api/exports/" + job["id"]
    assert client.get(path).json()["status"] == "ready"
    content = client.get(path + "?download=true").content
    assert len(PdfReader(io.BytesIO(content)).pages) > 0
    assert storage.joinpath(job["id"] + ".pdf").exists()


def test_sessions(client):
    other = sign("admin")
    sessions = client.get("/api/sessions").json()
    assert len(sessions) == 2
    key = next(s["key"] for s in sessions if not s["current"])
    assert client.delete("/api/sessions/" + key).is_success
    assert other.get("/api/me").status_code == 401
    assert client.put(
        "/api/password", json=dict(old="test-only-long", password="different-test")
    ).is_success
    assert client.get("/api/me").status_code == 401


def test_excel_and_driver(client):
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(client.get("/api/vehicles.xlsx").content))
    book.active.append(["ABC", "TRUCK", "Ops", True])
    buf = io.BytesIO()
    book.save(buf)

    def submit():
        return client.post(
            "/api/vehicles/import", files={"file": ("test.xlsx", buf.getvalue())}
        )

    assert submit().json() == {"count": 1}
    assert submit().status_code == 409
    driver = client.post(
        "/api/users",
        json=dict(
            email="driver@example.org",
            password="test-only-long",
            role="driver",
            department="Ops",
        ),
    ).json()
    path = "/api/vehicles/1/assignments"
    assert client.put(path + "?driver=" + str(driver["id"])).is_success
    assert client.get(path).json()[0]["ended"] is None
    assert client.put(path).is_success
    assert client.get(path).json()[0]["ended"]
    assert sign("driver").get(path).status_code == 403


def test_repair_evidence(client):
    i = upload(client)
    with Session.begin() as db:
        db.get(Inspection, i).status = "APPROVED"
    path = f"/api/inspections/{i}"

    def status(s):
        return client.post(
            path + "/status",
            json=dict(status=s, currency="KHR", priority="URGENT", cost_cents=1000000),
        )

    assert status("REPAIR_REQUIRED").is_success
    pic = io.BytesIO()
    Image.new("RGB", (200, 200), "gray").save(pic, "JPEG")
    for stage in ["before", "after"]:
        im = client.post(
            path + "/repair-images", files={"file": ("proof.jpg", pic.getvalue())}
        ).json()
        assert im["stage"] == stage
        assert client.get("/api/repair-images/" + im["id"]).content == pic.getvalue()
        assert status(
            "REPAIR_IN_PROGRESS" if stage == "before" else "REPAIR_VERIFIED"
        ).is_success
    r = client.get(path).json()["repair"]
    assert r["currency"] == "KHR" and len(r["images"]) == 2 and r["verified_at"]


def test_performance(client):
    from db import Attempt
    from usage import tokens

    assert tokens(
        {"usageMetadata": {"promptTokenCount": 23, "candidatesTokenCount": 18}}
    ) == {"input_tokens": 23, "output_tokens": 18}
    assert tokens({}) == {}
    assert client.get("/api/performance").json()["p95"] is None
    with Session.begin() as db:
        for t in [110, 210, 410, 870]:
            db.add(
                Attempt(
                    provider="vision",
                    model="one",
                    duration_ms=t,
                    mode="FAST",
                    outcome="ok",
                    input_tokens=12,
                    estimated_micros=1000,
                )
            )
        db.add(
            Attempt(provider="vision", model="one", duration_ms=12, outcome="cached")
        )
    stats = client.get("/api/performance").json()
    assert stats["requests"] == 4 and stats["p95"] == 870 and stats["p50"] == 210
    assert stats["input_tokens"] == 48 and stats["estimated_usd"] == 0.004


def test_budget():
    with pytest.raises(ValueError):
        vision.Config(
            name="Budget",
            model="test",
            endpoint="https://api.openai.com",
            adapter="OpenAI",
            daily_micro_usd=100,
        )


def test_notices(client):
    i = upload(client)
    run(i)
    n = client.get("/api/notices").json()[0]
    assert n["inspection"] == i
    assert client.post("/api/notices/" + str(n["id"]) + "/read").is_success
    (submission,) = client.get("/api/notices").json()
    assert "New inspection" in submission["message"]
    assert client.post(f"/api/notices/{submission['id']}/read").is_success
    assert not client.get("/api/notices").json()


def test_guided_telegram(client):
    from telegram_flow import advance, phrase

    assert client.post(
        "/api/vehicles", json={"number": "SV112", "kind": "TRUCK"}
    ).is_success
    state = {"preferred_language": "km"}
    for text, expected in [
        ("/inspect", "vehicle"),
        ("invalid", "unknown"),
        ("sv112", "purpose"),
        ("Delivery", "mode"),
        ("standard", "photo"),
    ]:
        state, key = advance(state, text, 1)
        assert key == expected
        assert phrase(key, state) != phrase(key, {"preferred_language": "en"})
    assert (
        state["vehicle"] == 1
        and state["purpose"] == "Delivery"
        and state["mode"] == "STANDARD"
    )
    state, key = advance(state, "/cancel", 1)
    assert state == {"preferred_language": "km"}


def test_telegram_webhook_disabled(client, monkeypatch):
    url = "/api/v1/telegram/webhook"
    assert client.post(url, json={}).status_code == 403
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_MODE", "webhook")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "x" * 40)
    assert (
        client.post(
            url, json={}, headers={"X-Telegram-Bot-Api-Secret-Token": "bad"}
        ).status_code
        == 403
    )


def test_analytics(client):
    upload(client)
    assert client.get("/api/analytics").json()["count"] == 1
    assert client.get("/api/analytics?department=other").json()["count"] == 0
    assert client.get("/api/analytics?format=xlsx").content.startswith(b"PK")
    assert b"INS/" in client.get("/api/analytics?format=csv").content
    assert (
        client.get("/api/analytics?start=2026-12-10&end=2026-10-01").status_code == 422
    )


def test_advanced_recheck(monkeypatch):
    async def second(*args, **kwargs):
        assert kwargs["review"]
        return dict(vehicle_type="TRUCK", damages=[], missing_views=["LEFT"])

    monkeypatch.setattr(vision, "request", second)
    result = dict(
        vehicle_type="TRUCK",
        damages=[
            dict(component_code="TRUCK_HOOD", damage_type="Dent", severity="MAJOR")
        ],
    )
    attempts = []
    from db import Photo

    asyncio.run(
        vision.recheck(
            None,
            Provider(name="test", model="vision"),
            "",
            result,
            15,
            attempts,
            Photo(id="test"),
        )
    )
    assert result["quality_issues"] and result["missing_views"] == ["LEFT"]
    assert len(result["damages"]) == 1 and attempts[0]["outcome"] == "ok"


def test_idempotent_submission(client):
    pic = io.BytesIO()
    Image.new("RGB", (220, 260), "white").save(pic, "PNG")

    def post(purpose):
        return client.post(
            "/api/v1/inspections",
            headers={"Idempotency-Key": "same-request"},
            data={"purpose": purpose},
            files={"files": ("test.png", pic.getvalue())},
        )

    assert post("test").json()["id"] == post("test").json()["id"]
    assert post("other").status_code == 409
    assert len(client.get("/api/notices").json()) == 1
    assert client.get("/api/v1/inspections").json()["total"] == 1
    assert client.get("/api/v1/inspections/1/history").is_success
    assert "/api/v1/health" in client.get("/api/openapi.json").json()["paths"]


def test_reset(client):
    u = client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    ).json()
    driver = sign("driver")
    link = client.post("/api/users/" + str(u["id"]) + "/reset").json()["url"]
    payload = dict(token=link.split("=")[-1], password="new-test-password")
    assert driver.post("/api/reset", json=payload).is_success
    assert driver.get("/api/me").status_code == 401
    assert driver.post("/api/reset", json=payload).status_code == 404


def test_container_check(client):
    from comparison import valid_container

    assert valid_container("CSQU3054383")
    assert not valid_container("CSQU3054389")
    assert (
        client.post(
            "/api/vehicles", json={"kind": "CONTAINER", "number": "CSQU3054389"}
        ).status_code
        == 422
    )


def test_comparison():
    from comparison import compare

    d = dict(
        component_code="TRUCK_HOOD",
        damage_type="Dent",
        side="FRONT",
        verified=True,
        severity="MINOR",
        bounding_box=[0.1, 0.2, 0.3, 0.4],
    )

    def report(damages):
        return {
            "photos": [{"id": "a", "result": {"damages": damages}}],
            "checklist": {},
        }

    assert (
        compare(report([dict(d, severity="MAJOR")]), report([d]))[0]["assessment"]
        == "Potentially worsened"
    )
    assert (
        "without confirmed match" in compare(report([]), report([d]))[0]["assessment"]
    )


def test_bot_settings(client, monkeypatch):
    import httpx
    from db import TelegramConfig, cipher
    from telegram_config import configuration

    path = "/api/telegram"
    token = "12345:" + "a" * 35
    assert client.get(path).json()["state"] == "disabled"
    assert client.post(path + "/test", json={"token": "bad"}).status_code == 422
    assert (
        client.post(
            path, json={"enabled": True}, headers={"x-csrf": "wrong"}
        ).status_code
        == 403
    )
    called = []

    def mock(self, url, **kwargs):
        called.append(url.split("/")[-1])
        result = (
            dict(username="demo_bot", is_bot=True)
            if url.endswith("/getMe")
            else {"url": ""}
        )
        return httpx.Response(
            200, json=dict(ok=True, result=result), request=httpx.Request("POST", url)
        )

    class FakeTelegram(httpx.Client):
        post = mock

    monkeypatch.setattr(httpx, "Client", FakeTelegram)

    assert client.post(path + "/test", json={"token": token}).json() == {
        "username": "demo_bot"
    }
    assert called == ["getMe", "getWebhookInfo"]
    assert not client.get(path).json()["configured"]
    assert client.post(path, json={"token": token, "enabled": True}).is_success
    with Session() as db:
        row = db.get(TelegramConfig, 1)
        assert (
            token not in row.secret
            and cipher().decrypt(row.secret.encode()).decode() == token
        )
        assert configuration(db)[:2] == (True, token)
    monkeypatch.setattr(main.cache, "get", lambda key: b"connected")
    result = client.get(path)
    assert token not in result.text and result.json()["state"] == "connected"
    assert client.post(path + "/test", json={}).is_success

    def rejected(self, url, **kwargs):
        return httpx.Response(401)

    monkeypatch.setattr(httpx.Client, "post", rejected)
    response = client.post(path, json={"token": token, "enabled": True})
    assert response.status_code == 422 and token not in response.text
    assert client.post(path, json={"enabled": False}).is_success
    assert client.get(path).json()["state"] == "disabled"


def test_bot_accounts(client, monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import bot
    from aiogram import Bot
    from aiogram.types import Update, Message
    from aiogram.fsm.storage.memory import MemoryStorage
    from telegram_flow import advance

    monkeypatch.setattr(bot.dp.fsm, "storage", MemoryStorage())
    answers = []

    async def answer(message, text, **kwargs):
        answers.append((message.chat.id, text))

    async def download(self, file, destination):
        Image.new("RGB", (400, 200), "white").save(destination, "JPEG")

    monkeypatch.setattr(Message, "answer", answer)
    monkeypatch.setattr(Bot, "download", download)
    from unittest.mock import AsyncMock
    card = AsyncMock()
    monkeypatch.setattr(Message, "answer_photo", card)
    first = 9876543210123

    async def scenario():
        async with Bot(token="12345:" + "a" * 35) as tg:

            async def send(sender, n, text=None, name=None, kind="private"):
                message = dict(
                    message_id=n, date=1700000000, chat=dict(id=sender, type=kind)
                )
                message["from"] = dict(
                    id=sender,
                    is_bot=False,
                    first_name="Alex",
                    last_name="Test",
                    username=name,
                )
                if text:
                    message["text"] = text
                else:
                    message["photo"] = [
                        dict(
                            file_id="photo",
                            file_unique_id="id",
                            width=400,
                            height=200,
                            file_size=100,
                        )
                    ]
                await bot.dp.feed_update(
                    tg, Update.model_validate(dict(update_id=n, message=message))
                )

            await send(11, 1, "/start", kind="group")
            assert not answers
            await send(first, 2, name="original")
            assert answers == [(first, "✅ បានទទួលរូបថតហើយ។ កំពុងពិនិត្យការខូចខាត…")]
            with Session() as db:
                ref = db.query(Inspection).one().ref()
            await send(22, 3, "/start")
            assert "ផ្ញើរូបថត" in answers[-1][1]
            assert "យើងរក្សាទុក" not in answers[-1][1]
            await send(22, 30, "/language en")
            assert "Send an image" in answers[-1][1]
            await send(22, 31, "/start")
            assert "Send a clear photo" in answers[-1][1]
            card.assert_not_awaited()
            await send(22, 4, "/history")
            assert "No inspections" in answers[-1][1]
            await send(22, 5, "/inspect")
            assert "What should I check" in answers[-1][1]
            await send(22, 6, "Pretrip")
            await send(22, 7, "STANDARD")
            before = len(answers)
            await send(22, 8)
            assert len(answers) == before + 1 and "Photo received" in answers[-1][1]
            with Session() as db:
                second = (
                    db.query(Inspection).order_by(Inspection.id.desc()).first().ref()
                )
            assert second != ref
            await send(first, 9, "/history", "updated")
            assert ref in answers[-1][1] and second not in answers[-1][1]

    asyncio.run(scenario())
    with Session() as db:
        assert {
            (p.telegram_message_id, p.telegram_language) for p in db.query(main.Photo)
        } == {(2, "km"), (8, "en")}
    path = "/api/telegram"
    result = client.get(path).json()
    assert result["count"] == 2
    assert [i["photos"] for i in result["uploads"]] == [1, 1]
    assert result["uploads"][0]["telegram"] == "22"
    gallery = client.get(f"{path}/accounts/{first}/photos").json()
    assert gallery["total"] == 1
    photo = gallery["photos"][0]
    assert photo["inspection"] == result["uploads"][1]["id"]
    preview = client.get(f"/api/photos/{photo['id']}?preview=true")
    assert preview.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(preview.content)).size == (400, 200)
    accounts = client.get(path + "?search=@updated").json()["accounts"]
    assert len(accounts) == 1
    a = accounts[0]
    assert a["telegram"] == str(first) and a["name"] == "Alex Test"
    assert a["inspections"] == 1 and a["last_seen"] >= a["first_seen"] > 0
    assert client.get(path + "?search=987654").json()["count"] == 1
    assert client.get(path + "?search=original").json()["count"] == 0
    assert len(client.get("/api/users").json()) == 1
    with Session() as db:
        owner = db.query(User).filter_by(telegram=str(first)).one()
        assert owner.role == "telegram"
        assert (
            client.post(
                "/api/login", json=dict(email=owner.email, password="test-only-long")
            ).status_code
            == 401
        )
        assert client.post(f"/api/users/{owner.id}/reset").status_code == 403
        assert client.post(f"/api/users/{owner.id}/toggle").status_code == 403
    client.post(
        "/api/users",
        json=dict(email="driver@example.org", role="driver", password="test-only-long"),
    )
    assert sign("driver").get(path).status_code == 403
    assert client.post(path + "/link/1", json={"telegram": "123"}).status_code == 404


def test_legacy_sender_and_concurrent_first_contact(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from aiogram.types import User as Sender

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    from bot import track_sender

    with Session.begin() as db:
        db.get(User, 1).telegram = "42"
    assert track_sender(Sender(id=42, is_bot=False, first_name="Sam")) == 1
    sender = Sender(id=1234, is_bot=False, first_name="Sam")
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(track_sender, [sender] * 4))
    assert len(set(ids)) == 1 and ids[0] != 1
    with Session() as db:
        assert db.get(User, 1).role == "admin"
        assert db.query(User).count() == 2


def test_poll_batches_and_disable(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import bot

    async def exercise():
        received = []
        second = asyncio.Event()

        async def deliver(bot_instance, update):
            received.append(update.update_id)
            if update.update_id == 1:
                await asyncio.wait_for(second.wait(), 1)
            else:
                second.set()

        async def updates(offset, **kwargs):
            assert "callback_query" in kwargs["allowed_updates"]
            if offset == 3:
                await asyncio.wait_for(second.wait(), 1)
            return [SimpleNamespace(update_id=offset or 1)]

        states = iter([("token", "r1"), ("token", "r1"), ("", "r2")])
        monkeypatch.setattr(bot, "polling_config", lambda: next(states))
        monkeypatch.setattr(bot.dp, "feed_update", deliver)
        redis = AsyncMock()
        await bot.poll(SimpleNamespace(token="token", get_updates=updates), redis, "r1")
        assert received == [1, 2]
        assert redis.set.await_count == 2
        redis.set.assert_awaited_with("sv:telegram:poll:r1", "connected", ex=30)

    asyncio.run(exercise())


def test_http_gateway_exact_match(client, monkeypatch):
    endpoint = "http://45.201.196.19:3003/v1/chat/completions"
    data = dict(
        name="My AI Route",
        model="codex/gpt-6.3-astra-medium",
        adapter="Compatible",
        endpoint=endpoint,
        enabled=False,
    )
    monkeypatch.delenv("AI_HTTP_GATEWAY_ENDPOINT", raising=False)
    assert client.post("/api/providers", json=data).status_code == 422
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", endpoint)
    for url in (
        endpoint + "?key=x",
        endpoint + "#x",
        endpoint + "/",
        endpoint.replace("3003", "3004"),
        endpoint.replace("45.201", "46.201"),
        endpoint.replace("://", "://user@"),
        endpoint.replace("/chat/completions", ""),
        "http://api.openai.com/v1/chat/completions",
    ):
        with pytest.raises(ValueError):
            vision.check_url(url, "Compatible")
    with pytest.raises(ValueError):
        vision.check_url(endpoint, "Custom")
    result = client.post("/api/providers", json=data)
    assert result.is_success
    with Session() as db:
        p = db.get(Provider, result.json()["id"])
        vision.check_url(p.endpoint, p.adapter)
        _, body, path = vision.payload(p, "image", "prompt")
        assert body["messages"][0]["content"][1]["type"] == "image_url"
        assert path == "choices.0.message.content"


def test_telegram_gallery_scope_and_pagination(client):
    from db import Photo

    client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    )
    path = "/api/telegram/accounts/111/photos"
    with Session.begin() as db:
        db.get(User, 1).telegram = "111"
        db.get(User, 2).telegram = "222"
    assert client.get(path).json()["total"] == 0
    assert client.get("/api/telegram/accounts/404/photos").status_code == 404
    upload(client)
    result = dict(
        vehicle_type="TRUCK", damages=[dict(severity="MAJOR", description="Dent")]
    )
    with Session.begin() as db:
        for i in range(25):
            item = Inspection(
                owner=1, source="telegram", status="AI_COMPLETED", mode="FAST"
            )
            db.add(item)
            db.flush()
            db.add(
                Photo(
                    id=f"p{i}",
                    inspection=item.id,
                    sha="original",
                    source="telegram",
                    result=result,
                )
            )
        db.add(
            Photo(
                id="extra",
                inspection=item.id,
                sha="album",
                source="telegram",
                error="Failed",
            )
        )
        db.add(Photo(id="staff", inspection=item.id, sha="added", source="web"))
        other = Inspection(owner=2, source="telegram")
        db.add(other)
        db.flush()
        db.add(Photo(id="other", inspection=other.id, sha="other", source="telegram"))
    pages = [client.get(f"{path}?page={n}").json() for n in range(1, 4)]
    assert [len(p["photos"]) for p in pages] == [12, 12, 2]
    assert pages[0]["total"] == 26
    photos = {p["id"]: p for page in pages for p in page["photos"]}
    assert set(photos) == {f"p{i}" for i in range(25)} | {"extra"}
    assert photos["p0"]["result"] == result
    assert photos["extra"]["error"] == "Failed"
    driver = sign("driver")
    assert driver.get(path).status_code == 403
    assert driver.get("/api/photos/p0?preview=true").status_code == 404
    assert TestClient(main.app).get(path).status_code == 401


def test_telegram_album_results(client, monkeypatch):
    import httpx, json
    from db import Photo, storage

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import jobs, telegram_results

    monkeypatch.setattr(jobs, "configuration", lambda db: (True, "fake", None, "test"))
    attempts = []

    def post(url, **kwargs):
        data = kwargs["data"]
        assert data["chat_id"] == "321"
        assert json.loads(data["reply_parameters"])["allow_sending_without_reply"]
        attempts.append(
            (
                json.loads(data["reply_parameters"])["message_id"],
                url.split("/")[-1],
                kwargs,
            )
        )
        return httpx.Response(429 if len(attempts) == 2 else 200, json={"ok": True})

    monkeypatch.setattr(telegram_results.telegram_client(), "post", post)
    issue = dict(
        component_code="TRUCK_FRONT_BUMPER",
        damage_type="កាងមុខប្រេះ",
        severity="MAJOR",
        recommendation="សូមឱ្យជាងពិនិត្យកាងមុខ។",
        bounding_box=[0.2, 0.2, 0.4, 0.3],
    )
    with Session.begin() as db:
        db.get(User, 1).telegram = "321"
        item = Inspection(
            owner=1, source="telegram", status="PARTIAL", purpose="Private purpose"
        )
        db.add(item)
        db.flush()
        for i, damages in enumerate(
            [[dict(issue, severity="MINOR", bounding_box=None), issue], [], None]
        ):
            p = Photo(
                inspection=item.id,
                source="telegram",
                telegram_language="km",
                telegram_message_id=11 + i,
                sha=str(i),
                result={"vehicle_type": "TRUCK", "damages": damages}
                if damages is not None
                else None,
            )
            db.add(p)
            db.flush()
            Image.new("RGB", (800, 600), "white").save(storage / p.id, "JPEG")
        db.add(Photo(inspection=item.id, source="web", sha="staff"))
    jobs.notify(item.id, item.run)
    with Session() as db:
        assert not db.get(Inspection, item.id).notified
    jobs.notify(item.id, item.run)
    jobs.notify(item.id, item.run)
    assert [(m, t) for m, t, _ in attempts] == [
        (11, "sendPhoto"),
        (12, "sendPhoto"),
        (12, "sendPhoto"),
        (13, "sendMessage"),
    ]
    result = attempts[0][2]
    text = result["data"]["caption"]
    assert "១. កាងមុខប្រេះ · ធ្ងន់" in text and issue["recommendation"] in text
    assert "ទីតាំងមិនច្បាស់" in text and "purpose" not in text
    assert "ហាមប្រើប្រាស់" in text
    assert "មិនឃើញ" in attempts[2][2]["data"]["caption"]
    assert "អនុញ្ញាត" in attempts[2][2]["data"]["caption"]
    assert "មិនទាន់អាចប្រើបានទេ" in attempts[3][2]["data"]["text"]
    assert "វិភាគមិនបាន" in attempts[3][2]["data"]["text"]
    image = Image.open(io.BytesIO(result["files"]["photo"][1]))
    assert image.size == (800, 600)
    assert image.getpixel((161, 200))[1] < 180
    assert image.getpixel((400, 200))[1] > 240
    with Session() as db:
        assert db.get(Inspection, item.id).notified
        original = db.query(Photo).filter_by(telegram_message_id=11).one()
        assert Image.open(storage / original.id).getpixel((161, 200)) == (255, 255, 255)


def test_caption_bounds_and_language():
    from db import Photo
    from telegram_results import caption

    d = dict(
        severity="CRITICAL", damage_type="ស្នាមប្រេះ" * 20, recommendation="ពិនិត្យ" * 60
    )
    photo = Photo(result={"damages": [d] * 100})
    text = caption(photo, "INS/26-012345")
    assert "បន្ទាន់" in text and "នៅសល់" in text
    assert len(text.encode("utf-16-le")) <= 2048
    photo.telegram_language = "en"
    photo.result = {
        "damages": [dict(d, damage_type="Dent", recommendation="Check panel.")]
    }
    assert "Dent · Critical" in caption(photo, "ref")
    assert "Check panel." in caption(photo, "ref")


def test_telegram_request_language(monkeypatch):
    import httpx, json

    def respond(req):
        prompt = json.loads(req.content)["messages"][0]["content"][0]["text"]
        assert "Khmer" in prompt and "recommendation" in prompt
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                dict(screen="allow", vehicle_type="CONTAINER", damages=[], components=[])
                            )
                        }
                    }
                ]
            },
        )

    async def check():
        p = Provider(
            adapter="Compatible",
            model="vision",
            endpoint="https://api.openai.com/v1/test",
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await vision.request(client, p, "mock", "FAST", language="km")

    asyncio.run(check())


@pytest.mark.parametrize("receipt_available", [True, False])
def test_chat_upload_through_analysis_to_telegram(client, monkeypatch, receipt_available):
    import httpx, json
    from aiogram import Bot
    from aiogram.types import Update, Message
    from aiogram.fsm.storage.memory import MemoryStorage

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import bot, jobs
    from unittest.mock import AsyncMock

    monkeypatch.setattr(bot.dp.fsm, "storage", MemoryStorage())
    from types import SimpleNamespace

    # Preserve the actual aiogram SendMessage awaitable and mock only transport.
    reply = AsyncMock(return_value=SimpleNamespace(message_id=94))
    if not receipt_available:
        reply.side_effect = TimeoutError
    monkeypatch.setattr(Bot, "__call__", reply)
    monkeypatch.setattr(
        jobs, "configuration", lambda db: (True, "12345:fake", None, "test")
    )
    config = dict(
        name="test",
        adapter="Compatible",
        model="vision",
        endpoint="https://api.openai.com/v1/test",
    )
    assert client.post("/api/providers", json=config).is_success

    async def download(self, file, destination):
        Image.new("RGB", (500, 300), "white").save(destination, "JPEG")

    monkeypatch.setattr(Bot, "download", download)

    async def upload_photo():
        async with Bot(token="12345:" + "a" * 35) as tg:
            message = {
                "message_id": 93,
                "date": 1700000000,
                "chat": {"id": 600, "type": "private"},
                "from": {"id": 600, "is_bot": False, "first_name": "Example"},
                "photo": [
                    dict(file_id="image", file_unique_id="x", width=500, height=300)
                ],
            }
            await bot.dp.feed_update(
                tg, Update.model_validate(dict(update_id=42, message=message))
            )

    import telegram_group
    from db import TelegramGroup

    origin = "http://1.1.1.1:8087" if receipt_available else "http://192.168.0.49:8087"
    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", origin)
    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_HTTP_ORIGIN", origin)
    group_calls = []
    monkeypatch.setattr(telegram_group, "configuration", jobs.configuration)
    monkeypatch.setattr(telegram_group, "schedule", jobs.group_send.run)
    with Session.begin() as db:
        db.add(TelegramGroup(id=1, bot=12345, chat=-123, title="Fleet", enabled=True, alerts=True))

    def group_post(url, data, files, **kwargs):
        group_calls.append((url.split("/")[-1], data, files["photo"]))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    import telegram_results
    monkeypatch.setattr(telegram_results.telegram_client(), "post", group_post)
    asyncio.run(upload_photo())
    assert group_calls == []

    def provider(request):
        assert (
            "Khmer" in json.loads(request.content)["messages"][0]["content"][0]["text"]
        )
        finding = dict(
            component_code="TRUCK_HOOD",
            damage_type="គម្របម៉ាស៊ីនកំពិត",
            severity="MODERATE",
            description="ស្នាមកំពិត",
            recommendation="ពិនិត្យគម្របម៉ាស៊ីន។",
            bounding_box=[0.1, 0.2, 0.4, 0.3],
        )
        result = dict(screen="allow", vehicle_type="TRUCK", components=[], damages=[finding])
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(result)}}]}
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(provider), **kwargs),
    )
    calls = []

    def telegram(request):
        if request.url.path == "/bot12345:fake/deleteMessage":
            assert b"message_id=94" in request.read()
            calls.append(request.url.path)
            return httpx.Response(200, json={"ok": True})
        assert request.url.path == "/bot12345:fake/sendPhoto"
        body = request.read()
        assert "ផ្អាកការប្រើប្រាស់".encode() in body
        assert (origin + "/view#view=").encode() in body
        assert b"image/jpeg" in body and b'"message_id": 93' in body
        assert "🟡 ១. គម្របម៉ាស៊ីនកំពិត".encode() in body
        assert "ពិនិត្យគម្របម៉ាស៊ីន។".encode() in body
        calls.append(request.url.path)
        return httpx.Response(200, json={"ok": True})

    def send(url, **kwargs):
        if kwargs.get("data", {}).get("chat_id") == -123:
            return group_post(url, **kwargs)
        if url.endswith("/sendPhoto"):
            assert kwargs["files"]["photo"] == group_calls[0][2]
            private = kwargs["data"]["caption"]
            assert "Example" not in private
            group_lines = group_calls[0][1]["caption"].splitlines()
            assert group_lines[2].startswith("🕒 ")
            assert group_lines[0] == "#" + item.ref()
            assert private.splitlines()[0] == "AI · " + item.ref()
            assert private.splitlines()[1:] == group_lines[3:]
        with httpx.Client(transport=httpx.MockTransport(telegram)) as http:
            return http.post(url, **kwargs)

    import telegram_results

    monkeypatch.setattr(telegram_results.telegram_client(), "post", send)
    monkeypatch.setattr(jobs.notify, "delay", jobs.notify.run)
    with Session() as db:
        item = db.query(Inspection).one()
    jobs.analyze(item.id, item.run)
    assert len(group_calls) == 1
    operation, flag, attachment = group_calls[0]
    assert set(flag) == {"chat_id", "caption", "caption_entities", "reply_markup"}
    assert json.loads(flag["caption_entities"]) == [
        {"type": "code", "offset": 0, "length": len("#" + item.ref())}
    ]
    rows = json.loads(flag["reply_markup"])["inline_keyboard"]
    assert len(rows) == len(rows[0]) == 1
    assert "Quick View" in rows[0][0]["text"]
    assert flag["caption"].splitlines()[1] == "👤 អ្នកផ្ញើ · Example"
    assert operation == "sendPhoto" and flag["chat_id"] == -123
    assert attachment[2] == "image/jpeg"
    assert Image.open(io.BytesIO(attachment[1])).getpixel((51, 90))[1] < 220
    assert "🟡 ១. គម្របម៉ាស៊ីនកំពិត" in flag["caption"] and "reply_parameters" not in flag
    assert "ពិនិត្យគម្របម៉ាស៊ីន។" in flag["caption"] and "ផ្អាកការប្រើប្រាស់" in flag["caption"]
    url = json.loads(flag["reply_markup"])["inline_keyboard"][0][0]["url"]
    assert url.startswith(origin + "/view#view=")
    public = TestClient(main.app)
    public.headers["x-report"] = url.split("#view=")[1]
    meta = public.get("/api/public/inspection").json()
    assert meta["ref"] == item.ref() and "owner" not in meta
    assert public.get("/api/public/inspection/photos/"+meta["selected"]).json()["analyzed"]
    reply.assert_awaited_once()
    assert "បានទទួលរូបថតហើយ" in reply.await_args.args[0].text
    expected = ["/bot12345:fake/sendPhoto"]
    if receipt_available:
        expected.append("/bot12345:fake/deleteMessage")
    assert calls == expected
    with Session() as db:
        assert db.get(Inspection, item.id).notified
        timing = db.query(main.TelegramTiming).one()
        assert timing.received_ms <= timing.image_ms == timing.driver_ms
        assert timing.driver_start_ms is None
        delivery = client.get(f"/api/inspections/{item.id}/photos/{timing.photo}/preview").json()["delivery"]
        group_time = delivery.pop("group")
        assert group_time["forward_ms"] is None and group_time["alert_ms"] >= 0
        assert not group_time["pending"] and not group_time["error"]
        assert delivery == dict(timing.durations(), pending=False)
        assert delivery["combined"] and delivery["total_ms"] == delivery["image_ms"]


def test_delete_only_after_photo_and_retry_cleanup(client, monkeypatch):
    from db import TelegramConfirmation, Photo

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import jobs

    monkeypatch.setattr(
        jobs, "configuration", lambda db: (True, "123:fake", None, "test")
    )
    with Session.begin() as db:
        db.get(User, 1).telegram = "777"
        item = Inspection(owner=1, source="telegram", status="PARTIAL")
        db.add(item)
        db.flush()
        db.add(
            TelegramConfirmation(
                inspection=item.id, chat_id=777, bot_id=123, message_id=81
            )
        )
        for mid in (71, 72):
            db.add(
                Photo(
                    inspection=item.id,
                    source="telegram",
                    telegram_message_id=mid,
                    sha=str(mid),
                )
            )
    events = []
    results = iter([None, "sendMessage", None, "sendPhoto"])
    deleted = iter([False, True])

    def deliver(token, chat, photo, ref, link):
        events.append(photo.telegram_message_id)
        return next(results)

    def delete(token, receipt):
        assert receipt.delivered and receipt.chat_id == 777
        events.append(receipt.message_id)
        return next(deleted)

    monkeypatch.setattr(jobs, "deliver", deliver)
    monkeypatch.setattr(jobs, "delete_confirmation", delete)
    jobs.notify(item.id, item.run)
    jobs.notify(item.id, item.run)
    assert events == [71, 71, 72]
    jobs.notify(item.id, item.run)
    assert events == [71, 71, 72, 72, 81]
    jobs.notify(item.id, item.run)
    jobs.recover()
    assert events == [71, 71, 72, 72, 81, 81]
    with Session() as db:
        assert db.query(TelegramConfirmation).count() == 0
        assert db.get(Inspection, item.id).notified


def test_single_border(monkeypatch, tmp_path):
    import telegram_results
    from db import Photo

    monkeypatch.setattr(telegram_results, "storage", tmp_path)
    Image.new("RGB", (640, 480), "#303030").save(tmp_path / "test", "PNG")
    p = Photo(
        id="test",
        result={
            "damages": [
                {"severity": "CRITICAL", "bounding_box": [0.25, 0.25, 0.5, 0.5]}
            ]
        },
    )
    out = Image.open(io.BytesIO(telegram_results.annotated(p)))
    # The left edge has one colored stroke, with no white inner line.
    assert out.getpixel((161, 200))[0] > 120
    assert all(max(out.getpixel((x, 200))) < 115 for x in range(163, 170))


def test_fast_route(client, monkeypatch):
    import httpx, json
    from types import SimpleNamespace

    gateway = "http://45.201.196.19:3003/v1/chat/completions"
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", gateway)
    provider = Provider(
        name="test", model="vision", adapter="Compatible", endpoint=gateway
    )
    assert not vision.fast_gateway(provider, "STANDARD")
    assert not vision.fast_gateway(provider, "ADVANCED")
    assert not vision.fast_gateway(
        Provider(adapter="Compatible", endpoint="https://api.openai.com"), "FAST"
    )

    def response(req):
        text = json.loads(req.content)["messages"][0]["content"][0]["text"]
        assert "Khmer" in text and "screen" in text and len(text) < 3300
        finding = dict(
            component_code="HOOD",
            severity="MINOR",
            damage_type="ស្នាមកំពិត",
            bounding_box=[0.2, 0.2, 0.3, 0.3],
            recommendation="ពិនិត្យ",
        )
        data = dict(
            screen="allow", vehicle_type="TRUCK", components=["HOOD", "TRUCK_CABIN"], damages=[finding]
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(data)}}]}
        )

    async def test():
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as c:
            result = await vision.request(c, provider, "test", "FAST", language="km")
            assert result["components"][0]["code"] == "TRUCK_HOOD"
            assert result["damages"][0]["component_code"] == "TRUCK_HOOD"
            assert result["damages"][0]["description"] == "ស្នាមកំពិត"
            assert result["damages"][0]["recommendation"] == "ពិនិត្យ"

    asyncio.run(test())
    with pytest.raises(ValueError):
        vision.Result.model_validate(
            vision.expand_fast(
                dict(vehicle_type="TRUCK", components=["INVALID"], damages=[])
            )
        )

    async def timeout(*args, **kwargs):
        raise asyncio.TimeoutError()

    monkeypatch.setattr(vision, "request", timeout)
    monkeypatch.setattr(vision, "prepare", lambda *args: "test")
    _, result, attempts = asyncio.run(
        vision.detect(
            None,
            main.Photo(id="test", sha="test"),
            "FAST",
            [provider],
            policy=SimpleNamespace(retries=2, timeout=45),
        )
    )
    assert (
        not result and len(attempts) == 1 and attempts[0]["outcome"] == "TimeoutError"
    )


def test_astra_fast_khmer(monkeypatch):
    import httpx, json

    endpoint = "http://45.201.196.19:3003/v1/chat/completions"
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", endpoint)
    p = Provider(model="codex/gpt-6.3-astra", adapter="Compatible", endpoint=endpoint)
    assert not vision.local_khmer(p, "FAST", "en")
    assert not vision.local_khmer(p, "FAST", None)
    assert not vision.local_khmer(p, "STANDARD", "km")
    assert not vision.local_khmer(p, "ADVANCED", "km")

    def respond(req):
        body = json.loads(req.content)
        assert body["reasoning_effort"] == "none"
        assert "thousandths" in body["messages"][0]["content"][0]["text"]
        data = dict(
            screen="allow", v="CONTAINER",
            c=[2],
            d=[
                [2, 3, "dent", [260, 520, 250, 190], 1],
                [0, 1, "ស្នាមផ្សេងទៀត", None],
            ],
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(data)}}]}
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            return await vision.request(c, p, "test", "FAST", language="km")

    first, second = asyncio.run(run())["damages"]
    assert first["bounding_box"] == [0.26, 0.52, 0.25, 0.19]
    assert first["component_code"] == "CONTAINER_LEFT_SIDE_PANEL"
    assert first["damage_type"] == "ស្នាមកំពិត"
    assert "ជម្រៅ" in first["recommendation"]
    assert "បន្ទាន់" in first["safety_warning"]
    assert second["bounding_box"] is None and second["damage_type"] == "ស្នាមផ្សេងទៀត"
    for box in ([0.2, 0.1, 0.1, 0.1], [900, 0, 150, 100], [0, 0, 0, 100]):
        data = dict(
            vehicle_type="TRUCK",
            components=[],
            damages=[["HOOD", "MINOR", box, "scratch"]],
        )
        with pytest.raises(ValueError):
            vision.Result.model_validate(vision.expand_fast(vision.unpack_damage(data)))


def test_fast_codes_and_metadata():
    data = dict(
        v="CONTAINER",
        c=[3, 17],
        d=[[17, 4, "bent", [50, 200, 500, 300]]],
        id="TEST",
        q=1,
    )
    result = vision.Result.model_validate(
        vision.expand_fast(vision.unpack_damage(data))
    )
    assert result.vehicle_identification["container_number"] == "TEST"
    assert result.quality_issues
    assert result.damages[0].component_code == "CONTAINER_BOTTOM_SIDE_RAILS"
    assert result.damages[0].severity == "CRITICAL" and result.damages[0].safety_warning
    for row in [
        [-1, 3, "dent", None],
        [2, 5, "dent", None],
        [True, 1, "dent", None],
        [2, 1, "dent"],
    ]:
        with pytest.raises(ValueError):
            vision.unpack_damage(dict(data, d=[row]))


def test_inspection_telegram_submitter_and_search(client):
    with Session.begin() as db:
        sender = User(
            email="sender@example.org",
            password=passwords.hash("test-only-long"),
            role="inspector",
            telegram="887766",
            telegram_name="Sok Dara",
            telegram_username="dara_test",
        )
        db.add(sender)
        db.flush()
        for source in ("telegram", "web"):
            db.add(
                Inspection(
                    owner=sender.id,
                    source=source,
                    status="AI_COMPLETED",
                    purpose="Damage scan",
                    mode="FAST",
                )
            )
    path = "/api/inspections"
    rows = client.get(path).json()["items"]
    assert "telegram_submitter" not in rows[0]
    expected = dict(name="Sok Dara", username="dara_test", telegram="887766")
    assert rows[1]["telegram_submitter"] == expected
    for term in ("@Dara_test", "sok", "887766", rows[1]["ref"]):
        result = client.get(path, params={"q": term, "status": "AI_COMPLETED"}).json()
        assert result["total"] == 1
        assert result["items"][0]["telegram_submitter"] == expected
    assert client.get(path, params={"q": "dara%"}).json()["total"] == 0
    sender_client = sign("sender")
    assert sender_client.get(path, params={"q": "dara_test"}).json()["total"] == 0
    assert all(
        "telegram_submitter" not in row
        for row in sender_client.get(path).json()["items"]
    )
    with Session.begin() as db:
        sender = db.query(User).filter_by(telegram="887766").one()
        sender.telegram_name = sender.telegram_username = None
    result = client.get(path, params={"q": "887766"}).json()
    assert result["items"][0]["telegram_submitter"] == dict(
        name=None, username=None, telegram="887766"
    )


def test_inspection_thumbnail_scope_and_album(client):
    from db import Photo

    item = upload(client)
    row = client.get("/api/inspections").json()["items"][0]
    assert row["id"] == item and len(row["photo_ids"]) == 1
    pid = row["photo_ids"][0]
    path = f"/api/photos/{pid}?thumbnail=true"
    thumb = client.get(path)
    assert thumb.headers["content-type"] == "image/jpeg"
    assert "private" in thumb.headers["cache-control"]
    with Image.open(io.BytesIO(thumb.content)) as image:
        assert image.size == (192, 96)
    assert TestClient(main.app).get(path).status_code == 401
    client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    )
    driver = sign("driver")
    assert driver.get(path).status_code == 404
    assert driver.get("/api/inspections").json()["items"] == []
    with Session.begin() as db:
        db.get(Photo, pid).telegram_message_id = 21
        db.add(
            Photo(
                id="album-first", inspection=item, sha="other", telegram_message_id=20
            )
        )
    assert client.get("/api/inspections").json()["items"][0]["photo_ids"] == [
        "album-first",
        pid,
    ]


def test_khmer_photo_preview(client):
    from db import Photo
    from telegram_results import annotated

    item = upload(client)
    pid = client.get("/api/inspections").json()["items"][0]["photo_ids"][0]
    path = f"/api/inspections/{item}/photos/{pid}/preview"
    assert not client.get(path).json()["analyzed"]
    assert client.get(path + "?image=true").status_code == 404
    assert client.get(path.replace(pid, "missing")).status_code == 404
    with Session.begin() as db:
        photo = db.get(Photo, pid)
        photo.result = dict(damages=[])
    empty = client.get(path).json()
    assert empty["analyzed"] and empty["findings"] == []
    with Session.begin() as db:
        photo = db.get(Photo, pid)
        photo.telegram_language = "en"
        photo.result = dict(
            damages=[
                dict(
                    severity="MINOR",
                    damage_type="Surface corrosion",
                    description="Rust",
                )
            ]
            * 6
            + [
                dict(
                    severity="CRITICAL",
                    damage_type="កំពិត",
                    recommendation="ជួសជុល",
                    bounding_box=[0.2, 0.2, 0.4, 0.4],
                )
            ]
        )
        expected = annotated(photo, khmer=True)
    data = client.get(path).json()
    rows = data["findings"]
    assert "ហាមប្រើប្រាស់" in data["driver_advice"]
    assert data["urgent"] and len(rows) == 7
    assert rows[0]["number"] == "១" and rows[0]["action"] == "ជួសជុល"
    assert rows[0]["located"] and not rows[1]["located"]
    assert rows[0]["box"] == [0.2, 0.2, 0.4, 0.4] and rows[1]["box"] is None
    assert rows[1]["label"] == "ច្រេះលើផ្ទៃ" and "Rust" in rows[1]["original"]
    assert client.get(path + "?image=true").content == expected
    assert client.get(f"/api/photos/{pid}").content != expected
    client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    )
    driver = sign("driver")
    for url in (path, path + "?image=true"):
        assert "no-store" in client.get(url).headers["cache-control"]
        assert TestClient(main.app).get(url).status_code == 401
        assert driver.get(url).status_code == 404


def test_live_monitor(client):
    from starlette.websockets import WebSocketDisconnect
    from db import Login

    url = "/api/admin/live"
    headers = {"origin": "http://testserver"}

    def denied(c, origin):
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect(url, headers=origin):
                pytest.fail("unauthorized connection")

    denied(client, {"origin": "https://wrong.example"})
    denied(TestClient(main.app), headers)
    client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    )
    driver = sign("driver")
    denied(driver, headers)
    assert driver.get("/api/admin/monitor").status_code == 403
    with client.websocket_connect(url, headers=headers) as ws:
        initial = ws.receive_json()["revision"]
        i = upload(driver)
        web = ws.receive_json()["revision"]
        assert web != initial
        with Session() as db:
            sender = User(
                email="chat@example.org",
                role="telegram",
                password="!",
                telegram="123456",
                telegram_name="Dara",
            )
            db.add(sender)
            db.flush()
            pic = io.BytesIO()
            Image.new("RGB", (300, 300), "red").save(pic, "PNG")
            item = workflow.submit(
                db, sender, [pic.getvalue()], "FAST", "test", source="telegram"
            )
        assert ws.receive_json()["revision"] != web
        dashboard = client.get("/api/admin/monitor").json()
        assert (
            dashboard["today"]
            == dashboard["submitters"]
            == dashboard["active"]
            == sum(dashboard["hourly"])
            == 2
        )
        assert dashboard["telegram"] == 1
        tg, web = dashboard["items"]
        assert (
            tg["submitter"] == "Dara"
            and tg["id"] == item.id
            and len(tg["photo_ids"]) == 1
        )
        assert web["submitter"] == "driver@example.org" and web["id"] == i
        notices = client.get("/api/notices").json()
        assert len(notices) == 2 and "Telegram · Dara" in notices[0]["message"]
        assert not driver.get("/api/notices").json()
        with Session.begin() as db:
            db.query(Login).delete()
        assert ws.receive()["type"] == "websocket.close"


def test_browser_push(client, monkeypatch):
    import browser_push as push
    from db import PushDevice, PushDelivery
    from requests import Response
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization as ser

    path = "/api/admin/push"
    assert TestClient(main.app).get(path).status_code == 401
    client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    )
    driver = sign("driver")
    assert driver.get(path).status_code == 403
    key = client.get(path).json()["key"]
    assert key == client.get(path).json()["key"]
    pub = (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)
    )
    data = dict(
        endpoint="https://jmt17.google.com/fcm/send/test",
        keys=dict(
            p256dh=base64.urlsafe_b64encode(pub).decode().rstrip("="),
            auth=base64.urlsafe_b64encode(b"x" * 16).decode().rstrip("="),
        ),
        sound=True,
    )
    assert (
        client.put(path, json=dict(data, endpoint="https://localhost/test")).status_code
        == 422
    )
    assert client.put(path, json=data, headers={"x-csrf": "wrong"}).status_code == 403
    assert client.put(path, json=data).is_success
    assert client.put(path, json=data).is_success
    assert client.get(path).json()["sound"]
    queued = []
    monkeypatch.setattr(push, "dispatch_push", queued.append)
    i = upload(driver)
    assert queued == [i]
    with Session() as db:
        device = db.query(PushDevice).one()
        assert data["endpoint"] not in device.secret
        assert db.query(PushDelivery).count() == 1
    posted = []

    def post(self, url, **kwargs):
        posted.append((url, kwargs))
        response = Response()
        response.status_code = 201
        response._content = b""
        return response

    monkeypatch.setattr(push.DirectSession, "post", post)
    push.deliver(i)
    assert len(posted) == 1
    url, kwargs = posted[0]
    assert url == data["endpoint"] and b"driver@example" not in kwargs["data"]
    assert "vapid" in str(kwargs["headers"]).lower()
    push.deliver()
    assert len(posted) == 1
    pic = io.BytesIO()
    Image.new("RGB", (300, 300), "red").save(pic, "PNG")
    with Session() as db:
        sender = User(
            email="t@example.org", role="telegram", password="!", telegram="1234"
        )
        db.add(sender)
        db.flush()
        telegram = workflow.submit(
            db,
            sender,
            [pic.getvalue()],
            "FAST",
            "test",
            source="telegram",
            request_key="chat",
        )
        workflow.submit(
            db,
            sender,
            [pic.getvalue()],
            "FAST",
            "test",
            source="telegram",
            request_key="chat",
        )
    assert queued == [i, telegram.id]
    sent = []

    def expired(device, key, body):
        sent.append(body)
        return 410

    monkeypatch.setattr(push, "send", expired)
    push.deliver()
    assert sent == [dict(id=telegram.id, ref=telegram.ref(), source="telegram")]
    assert not client.get(path).json()["enabled"]
    assert client.put(path, json=data).is_success
    upload(driver)
    assert client.delete(path).is_success
    push.deliver()
    assert len(sent) == 1


def test_notification_history_and_bulk_read(client):
    from db import Notice

    item = upload(client)
    client.post(
        "/api/users",
        json=dict(email="driver@example.org", password="test-only-long", role="driver"),
    )
    driver = sign("driver")
    path = "/api/notices/history"
    assert TestClient(main.app).get(path).status_code == 401
    with Session.begin() as db:
        admin = db.query(User).filter_by(role="admin").one()
        other = db.query(User).filter_by(role="driver").one()
        for n in range(35):
            db.add(Notice(owner=admin.id, inspection=item, message=f"ref-{n} · FAILED"))
        db.add(Notice(owner=other.id, inspection=item, message="driver alert"))
        db.add(Notice(owner=other.id, inspection=item, message="Admin · hidden"))
    first = client.get(path + "?unread=true").json()
    assert first["unread"] == 36 and len(first["items"]) == 30
    cutoff = first["items"][0]["id"]
    with Session.begin() as db:
        db.add(Notice(owner=admin.id, inspection=item, message="newer"))
    bulk = f"/api/notices/read-all?through={cutoff}"
    assert client.post(bulk, headers={"x-csrf": "wrong"}).status_code == 403
    assert client.post(bulk).json() == {"marked": 36}
    assert client.post(bulk).json() == {"marked": 0}
    assert [r["message"] for r in client.get("/api/notices").json()] == ["newer"]
    history = client.get(path).json()
    assert history["unread"] == 1 and not history["items"][0]["seen"]
    assert all(r["seen"] for r in history["items"][1:])
    older = client.get(path, params={"before": first["before"]}).json()
    assert len(older["items"]) == 6 and older["before"] is None
    assert not {r["id"] for r in first["items"]}.intersection(
        r["id"] for r in older["items"]
    )
    assert len(client.get(path + "?group=uploads").json()["items"]) == 1
    assert len(client.get(path + "?group=updates&q=ref-0").json()["items"]) == 1
    assert not client.get(path + "?q=%25").json()["items"]
    assert [r["message"] for r in driver.get(path).json()["items"]] == ["driver alert"]
    assert driver.post("/api/notices/read-all?through=9999").json() == {"marked": 1}
    assert client.get(path).json()["unread"] == 1
    with Session() as db:
        assert not db.query(Notice).filter_by(message="Admin · hidden").one().seen


def test_video_requests_stills_without_download_or_analysis(client, monkeypatch):
    from aiogram import Bot
    from aiogram.types import Update
    from aiogram.fsm.storage.memory import MemoryStorage
    from unittest.mock import AsyncMock

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import bot

    monkeypatch.setattr(bot.dp.fsm, "storage", MemoryStorage())
    send, download = AsyncMock(), AsyncMock()
    monkeypatch.setattr(Bot, "__call__", send)
    monkeypatch.setattr(Bot, "download", download)

    async def run():
        async with Bot(token="12345:" + "a" * 35) as tg:
            for i, (kind, attrs) in enumerate(
                [
                    ("video", dict(duration=10, width=640, height=480)),
                    ("video_note", dict(duration=8, length=480)),
                    ("animation", dict(duration=4, width=600, height=400)),
                    ("document", dict(mime_type="video/mp4")),
                    ("document", dict(file_name="container.MOV")),
                ],
                1,
            ):
                msg = {
                    "message_id": i,
                    "date": 1700000000,
                    "chat": {"id": 600, "type": "private"},
                    "from": {"id": 600, "is_bot": False, "first_name": "Test"},
                    kind: dict(file_id="abc", file_unique_id="z", **attrs),
                }
                await bot.dp.feed_update(
                    tg, Update.model_validate(dict(update_id=i, message=msg))
                )
                assert "រូបថតច្បាស់" in send.await_args.args[0].text

    asyncio.run(run())
    assert send.await_count == 5
    download.assert_not_awaited()
    with Session() as db:
        assert not db.query(Inspection).count()


def test_telegram_timing_retry(client, monkeypatch):
    from types import SimpleNamespace
    from db import Photo, TelegramTiming

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import jobs

    monkeypatch.setattr(jobs, "configuration", lambda db: (True, "fake", None, "test"))
    clock = iter([5000, 35421])
    monkeypatch.setattr(
        jobs,
        "time",
        SimpleNamespace(time=lambda: 4.9, time_ns=lambda: next(clock) * 1000000),
    )
    sent = []

    def image(*args):
        sent.append("image")
        return next(attempts)

    attempts = iter([None, "sendPhoto"])
    monkeypatch.setattr(jobs, "deliver", image)
    with Session.begin() as db:
        db.get(User, 1).telegram = "111"
        item = Inspection(owner=1, source="telegram", status="AI_COMPLETED")
        db.add(item)
        db.flush()
        photo = Photo(
            inspection=item.id, source="telegram", sha="test", result={"damages": []}
        )
        db.add(photo)
        db.flush()
        db.add(TelegramTiming(photo=photo.id, run=item.run, received_ms=1000))
    jobs.notify(item.id, item.run)
    with Session() as db:
        row = db.get(TelegramTiming, photo.id)
        assert (
            row.image_ms is None
            and row.driver_ms is None
            and row.durations()["total_ms"] is None
        )
    jobs.notify(item.id, item.run)
    jobs.notify(item.id, item.run)
    assert sent == ["image","image"]
    with Session() as db:
        row = db.get(TelegramTiming, photo.id)
        assert row.durations() == dict(
            combined=True,
            image_ms=34421,
            driver_send_ms=None,
            after_image_ms=0,
            total_ms=34421,
            accepted_ms=35421,
        )


def test_result_buttons(client, monkeypatch):
    import httpx, json
    from db import Photo, storage
    from telegram_actions import respond

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import jobs, telegram_results

    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", "https://viewer.example.org")
    path = "/api/telegram/actions"
    enabled = dict(good=True, bad=True, retry=True)
    assert not any(client.get("/api/telegram").json()["actions"].values())
    assert (
        client.post(path, json=enabled, headers={"x-csrf": "wrong"}).status_code == 403
    )
    with Session.begin() as db:
        db.add(
            User(
                email="viewer@example.org",
                password=db.get(User, 1).password,
                role="viewer",
            )
        )
        db.get(User, 1).telegram = "321"
        item = Inspection(owner=1, source="telegram", mode="FAST", status="PARTIAL")
        db.add(item)
        db.flush()
        for mid in (10, 11):
            photo = Photo(
                inspection=item.id,
                source="telegram",
                telegram_message_id=mid,
                telegram_language="en",
                sha=str(mid),
                result=dict(vehicle_type="TRUCK", damages=[]) if mid == 10 else None,
            )
            db.add(photo)
            db.flush()
            Image.new("RGB", (300, 200), "white").save(storage / photo.id, "JPEG")
    assert sign("viewer").post(path, json=enabled).status_code == 403
    assert client.post(path, json=enabled).json() == enabled
    rows = []

    def post(url, **kwargs):
        buttons = json.loads(kwargs["data"]["reply_markup"])["inline_keyboard"]
        if url.endswith("/sendPhoto"):
            assert buttons[1][0]["url"].startswith("https://viewer.example.org/view#view=")
        else:
            assert len(buttons) == 1
        rows.append(buttons[0])
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(jobs, "configuration", lambda db: (True, "fake", None, "test"))
    monkeypatch.setattr(telegram_results.telegram_client(), "post", post)
    jobs.notify(item.id, item.run)
    assert [len(row) for row in rows] == [3, 1]
    good, bad, retry = [b["callback_data"] for b in rows[0]]
    from bot import result_action
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    query = SimpleNamespace(
        data=good,
        from_user=SimpleNamespace(id=321),
        message=SimpleNamespace(chat=SimpleNamespace(type="private", id=321)),
        answer=AsyncMock(),
    )
    asyncio.run(result_action(query))
    query.answer.assert_awaited_once_with("👍 Good · Saved")
    query.message.chat.type = "group"
    asyncio.run(result_action(query))
    assert "Unavailable" in query.answer.await_args.args[0]
    assert "Unavailable" in respond(good, 222)
    for data in (good, good, bad):
        assert "Saved" in respond(data, 321)
    assert client.post(path, json=dict(enabled, retry=False)).is_success
    assert "Unavailable" in respond(retry, 321)
    assert client.post(path, json=enabled).is_success
    assert "Analyzing" in respond(retry, 321)
    assert "already" in respond(retry, 321)
    assert client.get("/api/telegram").json()["action_totals"] == dict(
        good=0, bad=1, retry=1
    )
    with Session.begin() as db:
        new = db.query(Inspection).filter(Inspection.id != item.id).one()
        assert new.bypass_cache and new.mode == "FAST"
        assert (
            db.query(Photo).filter_by(inspection=new.id).one().telegram_message_id == 10
        )
        db.get(Inspection, item.id).run = "new"
    assert "Unavailable" in respond(good, 321)


def test_remembered_session(client, monkeypatch):
    import db, monitor, sign_in

    c = TestClient(main.app)
    creds = dict(email="admin@example.org", password="test-only-long")
    response = c.post("/api/v1/auth/login", json=dict(creds, remember=True))
    assert response.is_success
    cookie = response.headers["set-cookie"]
    assert f"Max-Age={sign_in.COOKIE_SECONDS}" in cookie
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    sid = db.digest(c.cookies["sv"])
    ordinary = db.digest(client.cookies["sv"])
    with Session() as session:
        assert session.get(db.Login, sid).expires is None
        assert 28795 <= session.get(db.Login, ordinary).expires - db.now() <= 28800
    later = db.now() + 730 * 86400
    monkeypatch.setattr(db, "now", lambda: later)
    assert client.get("/api/me").status_code == 401
    assert monitor.revision(sid) and not monitor.revision(ordinary)
    renewed = c.get("/api/me")
    assert f"Max-Age={sign_in.COOKIE_SECONDS}" in renewed.headers["set-cookie"]
    assert c.get("/api/sessions").json()[0]["expires"] is None
    assert c.post("/api/logout").status_code == 403
    assert c.post("/api/logout", headers={"x-csrf": renewed.json()["csrf"]}).is_success
    assert not monitor.revision(sid)


def test_remembered_session_revocation(client):
    c = TestClient(main.app)
    creds = dict(email="admin@example.org", password="test-only-long", remember=True)
    assert c.post("/api/login", json=creds).is_success
    key = next(
        s["key"] for s in client.get("/api/sessions").json() if s["expires"] is None
    )
    assert client.delete("/api/sessions/" + key).is_success
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json=creds).is_success
    assert client.put(
        "/api/password", json=dict(old=creds["password"], password="changed-password")
    ).is_success
    assert c.get("/api/me").status_code == 401


def test_login_cooldown(client, monkeypatch):
    import sign_in
    from db import digest

    calls = []

    def blocked(script, n, email, ip, *args):
        calls.append((email, ip))
        return 83

    monkeypatch.setattr(main.cache, "eval", blocked)
    monkeypatch.setenv("LOGIN_PROXY_HOST", "web")
    monkeypatch.setattr(
        sign_in.socket, "getaddrinfo", lambda *a: [(0, 0, 0, 0, ("10.2.0.1", 80))]
    )
    for peer, expected in [("10.2.0.1", "192.0.2.5"), ("10.2.0.2", "10.2.0.2")]:
        c = TestClient(main.app, client=(peer, 3210))
        r = c.post(
            "/api/login",
            json=dict(email=" ADMIN@example.org ", password="test-only-long"),
            headers={"X-Forwarded-For": "192.0.2.5"},
        )
        assert r.status_code == 429 and r.headers["retry-after"] == "83"
        assert "set-cookie" not in r.headers
        assert calls[-1] == (
            "sv:auth:email:" + digest("admin@example.org"),
            "sv:auth:ip:" + digest(expected),
        )


def test_group_setup_and_recovery(client, monkeypatch):
    import httpx
    import telegram_group as group
    import telegram_results
    from db import GroupDelivery, Photo

    path = "/api/telegram/group"
    config = dict(chat="-123", enabled=True, alerts=True)
    assert not client.get("/api/telegram").json()["group"]["enabled"]
    assert client.post(path, json=dict(config, chat="123")).status_code == 422
    assert client.post(path, json=config, headers={"x-csrf": "bad"}).status_code == 403
    with Session.begin() as db:
        db.get(User, 1).telegram = "321"
        db.add(User(email="viewer@example.org", role="viewer", password=db.get(User, 1).password))
    viewer = sign("viewer")
    assert viewer.post(path, json=config).status_code == 403
    assert viewer.post(path+"/test", json=config).status_code == 403
    monkeypatch.setattr(group, "configuration", lambda db: (True, "12345:fake", None, "test"))
    status = {"status": "left"}
    def check(self, url, **kwargs):
        if url.endswith("getChat"):
            result = dict(id=-123, type="group", title="Fleet")
        else:
            assert url.endswith("getChatMember")
            result = status
        return httpx.Response(200, json=dict(ok=True, result=result))
    with monkeypatch.context() as m:
        original = httpx.Client.post
        def intercept(self, url, **kw):
            if str(url).startswith("https://api.telegram.org/"):
                return check(self, url, **kw)
            return original(self, url, **kw)
        m.setattr(httpx.Client, "post", intercept)
        assert client.post(path, json=config).status_code == 422
        status.update(status="administrator")
        assert client.post(path+"/test", json=config).json() == {"title":"Fleet"}
        assert not client.get("/api/telegram").json()["group"]["enabled"]
        assert client.post(path, json=config).is_success
    upload(client)
    queued = []
    monkeypatch.setattr(group, "schedule", queued.append)
    images = []
    for color in ("red", "blue"):
        buf = io.BytesIO()
        Image.new("RGB", (300, 300), color).save(buf, "JPEG")
        images.append(buf.getvalue())
    with Session() as db:
        args = [db, db.get(User, 1), images + images, "FAST", "test"]
        opts = dict(source="telegram", telegram_messages=[1,2,3,4])
        for _ in range(2):
            workflow.submit(*args, **opts, telegram_bot_id=12345, request_key="album")
        workflow.submit(*args, **opts, bypass_cache=True)
        assert queued == [] and group.pending(db) == []
        ids = [r.photo for r in db.query(GroupDelivery)]
        assert len(ids) == 2
        album = db.get(Inspection, db.get(Photo, ids[0]).inspection)
        db.get(Photo, ids[0]).result = dict(telegram_screen="allow", damages=[])
        for status in ("AI_PROCESSING", "AI_PRELIMINARY_COMPLETED", "FAILED", "CANCELLED"):
            album.status = status
            db.commit()
            assert group.pending(db) == []
            group.deliver(ids[0])
            db.refresh(db.get(GroupDelivery, ids[0]))
            assert db.get(GroupDelivery, ids[0]).forwarded is None
        album.status = "PARTIAL"
        db.commit()
        assert group.pending(db) == [ids[0]]
        db.get(Photo, ids[0]).result = dict(telegram_screen="allow", damages=[dict(damage_type="កំពិត", severity="MINOR")])
        db.get(Photo, ids[1]).result = dict(telegram_screen="allow", damages=[])
        album.status = "AI_COMPLETED"
        db.commit()
        assert set(group.pending(db)) == set(ids)
    calls = []
    def post(url, data, files, **kw):
        assert url.endswith("/sendPhoto")
        assert Image.open(io.BytesIO(files["photo"][1])).height >= 300
        calls.append(data)
        if len(calls) == 1:
            return httpx.Response(429, json=dict(parameters=dict(retry_after=30)))
        return httpx.Response(200, json=dict(ok=True, result=dict(message_id=123)))
    monkeypatch.setattr(telegram_results.telegram_client(), "post", post)
    first, second = ids
    group.deliver(first)
    group.deliver(first)
    assert len(calls) == 1
    with Session.begin() as db:
        delivery = db.get(GroupDelivery, first)
        assert delivery.error and not delivery.flagged and not delivery.forwarded
        delivery.due = 1

    group.deliver(first)
    group.deliver(first)
    group.deliver(first)
    assert len(calls) == 2
    assert all("reply_parameters" not in call and "from_chat_id" not in call for call in calls)
    stats = client.get("/api/telegram").json()["group"]
    assert stats["forwarded"] == 0 and stats["flagged"] == 1
    group.deliver(second)
    group.deliver(second)
    assert len(calls) == 3
    with Session.begin() as db:
        delivery = db.get(GroupDelivery, second)
        assert delivery.due is None and delivery.flagged == 123
        # Simulate a pending photo when an administrator pauses the group.
        delivery.flagged = None
        delivery.due = 1
    assert client.post(path, json=dict(config, enabled=False)).is_success
    group.deliver(second)
    assert len(calls) == 3


def test_quick_view_scope(client, monkeypatch):
    from db import Photo, Share, digest
    import quick_view
    from telegram_results import caption
    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", "https://example.org")
    first, second = upload(client), upload(client)
    with Session.begin() as db:
        item = db.get(Inspection, first)
        photo = db.query(Photo).filter_by(inspection=first).one()
        other = db.query(Photo).filter_by(inspection=second).one()
        photo.result = dict(damages=[dict(
            severity="MAJOR", damage_type="កំពិត", description="កំពិត",
            recommendation="ពិនិត្យ", bounding_box=[0.1,0.2,0.2,0.3]
        )]*13)
        text = caption(photo, item.ref())
        assert "នៅសល់" in text and "ហាមប្រើប្រាស់" in text
        def issue():
            return quick_view.button(db,item,photo)["inline_keyboard"][0][0]["url"].split("#view=")[1]
        token, expired = issue(), issue()
        db.flush()
        db.get(Share,digest(expired)).expires=1
    path = "/api/public/inspection"
    guest = TestClient(main.app)
    for bad in ("", expired, token+"x", str(first)):
        assert guest.get(path,headers={"x-report":bad}).status_code==404
    guest.headers["x-report"]=token
    assert guest.get(path).json()["photo_ids"] == [photo.id]
    assert guest.get("/api/shared").status_code == 404
    assert guest.get("/api/inspections").status_code == 401
    assert guest.post(path,json={}).status_code == 405
    for suffix in ("","?image=original","?image=annotated"):
        resp=guest.get(path+"/photos/"+photo.id+suffix)
        assert resp.status_code==200 and "no-store" in resp.headers["cache-control"]
        if suffix:
            assert resp.content.startswith(b"\xff\xd8")
        else:
            assert len(resp.json()["findings"])==13 and "delivery" not in resp.json()
        assert guest.get(path+"/photos/"+other.id+suffix).status_code==404
    assert client.delete(f"/api/inspections/{first}/share").is_success
    assert guest.get(path).status_code==404
    assert guest.get(path+"/photos/"+photo.id+"?image=original").status_code==404


def test_dynamic_quick_view_origin(monkeypatch):
    import httpx
    import quick_view
    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", "quick-tunnel")
    host = {"hostname": "test-abc.trycloudflare.com"}
    def reply(self, url):
        return httpx.Response(200, request=httpx.Request("GET",url), json=host)
    monkeypatch.setattr(httpx.Client, "get", reply)
    assert quick_view.base_url() == "https://test-abc.trycloudflare.com"
    host["hostname"] = "new-abc.trycloudflare.com"
    assert quick_view.base_url() == "https://new-abc.trycloudflare.com"
    host["hostname"] = "test.trycloudflare.com.example.org"
    assert quick_view.base_url() == ""


@pytest.mark.parametrize("complete", [True, False])
def test_album_only_dispatched_after_final_commit(client, monkeypatch, complete):
    import telegram_group
    from db import TelegramGroup, Photo

    with Session.begin() as db:
        db.add(TelegramGroup(id=1, bot=123, chat=-321, title="Fleet", enabled=True, alerts=True))
        db.get(User, 1).telegram = "777"
    images = []
    for color in ("white", "black"):
        buf = io.BytesIO()
        Image.new("RGB", (200, 200), color).save(buf, "JPEG")
        images.append(buf.getvalue())
    sent = []

    def scheduled(pid):
        with Session() as db:
            item = db.get(Inspection, db.get(Photo, pid).inspection)
            sent.append((pid, item.status))

    async def detect(_client, photo, *_args):
        if not complete and photo.telegram_message_id == 2:
            return photo.id, None, []
        return photo.id, {"telegram_screen": "allow", "damages": []}, [dict(
            photo=photo.id, provider="mock", duration_ms=1, outcome="ok", model="test"
        )]

    monkeypatch.setattr(telegram_group, "schedule", scheduled)
    monkeypatch.setattr(pipeline, "detect", detect)
    monkeypatch.setattr(pipeline, "route", lambda *_: [object()])
    with Session() as db:
        item = workflow.submit(db, db.get(User, 1), images, "FAST", "album", source="telegram",
                               telegram_messages=[1, 2], telegram_bot_id=123)
        assert not sent and not telegram_group.pending(db)
    run(item.id)
    with Session() as db:
        assert db.get(Inspection, item.id).status == ("AI_COMPLETED" if complete else "PARTIAL")
        assert len(sent) == (2 if complete else 1)
        assert set(sent) == {(pid, "AI_COMPLETED" if complete else "PARTIAL") for pid in telegram_group.pending(db)}
        assert all(db.get(Photo, pid).result for pid, _ in sent)

def test_group_sender_and_caption_limits():
    from db import Photo
    from telegram_results import caption
    from telegram_group import sender_name

    user = User(telegram_name="  Nget\n Tim ", telegram_username="example")
    assert sender_name(user) == "Nget Tim"
    user.telegram_name = " "
    assert sender_name(user) == "@example"
    user.telegram_name = "🚛" * 300
    photo = Photo(telegram_language="en", result={"damages": [
        dict(severity="MAJOR", damage_type="Dent", recommendation="Check panel.")
    ] * 100})
    text = caption(photo, "INS/26-000062", sender=sender_name(user))
    assert "👤 Sender · 🚛" in text and "DO NOT USE" in text
    assert len(text.encode("utf-16-le")) <= 2048


def test_telegram_danger_summary_keeps_annotation_numbers():
    from db import Photo
    from telegram_results import caption, preview_findings

    photo = Photo(telegram_language="km", result={"damages": [
        dict(severity="MINOR", damage_type="ស្នាមឆ្កូត", safety_warning="hazard"),
        dict(severity="MODERATE", damage_type="កំពិត"),
        dict(severity="MAJOR", damage_type="រហែក"),
        dict(severity="CRITICAL", damage_type="បែកបាក់"),
    ]})
    text = caption(photo, "ref")
    assert "១. បែកបាក់ · បន្ទាន់" in text
    assert "២. រហែក · ធ្ងន់ធ្ងរ" in text
    assert "🟡 ៣. កំពិត" in text
    assert "🔵 ៤. ស្នាមឆ្កូត" in text and "⚠️" in text
    assert len(preview_findings(photo)["findings"]) == 4


@pytest.mark.parametrize("skipped", [False, True])
def test_group_rust_result_once(client, monkeypatch, skipped):
    import httpx
    import telegram_group
    import telegram_results
    from db import GroupDelivery, Photo, TelegramGroup, storage

    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", "https://viewer.example.org")
    monkeypatch.setattr(telegram_group, "configuration", lambda db: (True, "123:fake", None, None))
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})

    monkeypatch.setattr(telegram_results.telegram_client(), "post", post)
    with Session.begin() as db:
        db.get(User, 1).telegram = "321"
        group = TelegramGroup(id=1, bot=123, chat=-123, title="Fleet", enabled=True, alerts=True)
        item = Inspection(owner=1, source="telegram", status="AI_COMPLETED")
        db.add_all([group, item])
        db.flush()
        photo = Photo(inspection=item.id, source="telegram", sha="test", telegram_language="km",
                      result={"telegram_screen": "allow", "vehicle_type": "CONTAINER", "damages": [
                          dict(severity="MODERATE", damage_type="ស្នាមច្រេះ", bounding_box=[0.1, 0.2, 0.4, 0.3])
                      ]})
        db.add(photo)
        db.flush()
        pid = photo.id
        Image.new("RGB", (300, 200), "white").save(storage / pid, "JPEG")
        row = GroupDelivery(photo=pid, revision=group.revision, sender=321)
        db.add(row)
        db.flush()
        if skipped:
            row.due = None

    telegram_group.deliver(pid)
    assert len(calls) == (0 if skipped else 1)
    telegram_group.deliver(pid)
    telegram_group.deliver(pid, recover_skipped=True)
    telegram_group.deliver(pid, recover_skipped=True)
    assert len(calls) == 1
    assert calls[0]["files"]["photo"][2] == "image/jpeg"
    assert "🟡 ១. ស្នាមច្រេះ" in calls[0]["data"]["caption"]
    assert "/view#view=" in calls[0]["data"]["reply_markup"]


def test_group_local_timestamp_and_driver_check():
    from datetime import datetime, timezone
    from db import Photo
    from telegram_results import caption

    photo = Photo(telegram_language="km", result=dict(vehicle_type="CONTAINER", damages=[]))
    ts = datetime(2026, 12, 22, 4, 20, tzinfo=timezone.utc).timestamp()
    group = caption(photo, "INS", sender="Example", submitted_at=ts)
    assert "👤 អ្នកផ្ញើ · Example\n🕒 Tue, Dec 22 11:20 AM\n✅" in group
    assert "🕒" not in caption(photo, "INS")
    assert "Wed, Dec 23 12:20 AM" in caption(photo, "INS", sender="Example", submitted_at=ts+13*3600)
    for severity in ("MINOR", "MODERATE", "MAJOR", "CRITICAL"):
        photo.result["damages"] = [dict(severity=severity)]
        assert "✅" not in caption(photo, "INS")


def test_inspector_driver_permission(client):
    from db import Photo
    iid = upload(client)
    with Session.begin() as db:
        item = db.get(Inspection, iid)
        item.status = "UNDER_REVIEW"
        photo = db.query(Photo).filter_by(inspection=iid).one()
        pid = photo.id
        photo.result = dict(vehicle_type="CONTAINER", components=[], damages=[], quality_issues=["dark"])
    path = f"/api/inspections/{iid}"
    payload = dict(status="APPROVED", clear_driver=True)
    assert client.post(path + "/status", json=payload).status_code == 409
    with Session.begin() as db:
        photo = db.get(Photo, pid)
        photo.result = dict(photo.result, quality_issues=[])
    assert client.post(path + "/status", json=payload).is_success
    assert client.get(path).json()["driver_cleared"]
    view = client.get(path + f"/photos/{pid}/preview").json()
    assert view["driver_advice"].startswith("✅ អ្នកត្រួតពិនិត្យ")
    assert client.post(path + "/status", json=dict(status="REPAIR_REQUIRED")).is_success
    assert not client.get(path).json()["driver_cleared"]


def test_upload_limits_and_permissions(client, monkeypatch):
    path = "/api/settings/upload-limit"
    with Session.begin() as db:
        db.add(User(email="viewer@example.org", password=db.get(User, 1).password, role="viewer"))
    assert sign("viewer").put(path, json={"upload_limit": 4}).status_code == 403
    assert client.put(path, json={"upload_limit": 1}, headers={"x-csrf":"bad"}).status_code == 403
    for invalid in (0, -1, 51, 1.5, True, "3"):
        assert client.put(path, json={"upload_limit": invalid}).status_code == 422
    assert client.put("/api/settings", json=dict(retries=0, timeout=22)).is_success
    for count in (2, 3, 4, 5, 50, 13, 1):
        assert client.put(path, json={"upload_limit": count}).is_success
        assert client.get("/api/me").json()["upload_limit"] == count
        assert client.get("/api/telegram").json()["upload_limit"] == count
    assert client.get("/api/settings").json()["timeout"] == 22
    assert client.put("/api/settings", json=dict(timeout=20)).json()["upload_limit"] == 1
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), "blue").save(buf, "JPEG")
    f = ("files", ("upload.jpg", buf.getvalue(), "image/jpeg"))
    assert client.post("/api/inspections", files=[f, f]).status_code == 413
    assert client.post("/api/inspections", files=[f]).is_success
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import bot
    async def batch():
        m = SimpleNamespace(media_group_id="album", message_id=1, photo=[object()], answer=AsyncMock())
        second = SimpleNamespace(media_group_id="album", message_id=2, photo=[object()])
        state = SimpleNamespace(get_data=AsyncMock(return_value={}))
        await asyncio.gather(bot.scan(m, 1, state, 1), bot.scan(second, 1, state, 1))
        assert "អតិបរមា 1 រូប" in m.answer.await_args.args[0]
    asyncio.run(batch())


def test_severity_markers_in_preview_caption_and_image(tmp_path, monkeypatch):
    import telegram_results as results
    from db import Photo

    monkeypatch.setattr(results, "storage", tmp_path)
    Image.new("RGB", (1000, 800), "white").save(tmp_path / "sample", "PNG")
    issues = [dict(severity=severity, damage_type="ស្នាមច្រេះ",
                   bounding_box=[0.12, 0.12 + i * 0.18, 0.4, 0.09])
              for i, severity in enumerate(results.LEVELS)]
    photo = Photo(id="sample", telegram_language="km",
                  result=dict(vehicle_type="CONTAINER", damages=issues))
    rows = results.preview_findings(photo)["findings"]
    assert [d["icon"] for d in rows] == ["🛑", "🔶", "🟡", "🔵", "◻️"]
    assert [d["color"] for d in rows] == ["#a60c39", "#d33721", "#b15900", "#007765", "#4a5b75"]
    text = results.caption(photo, "test", sender="Example", submitted_at=1797913904)
    assert "🛑 ១." in text and "🔶 ២." in text and "🔵 ៤." in text and "◻️ ៥." in text
    rendered = Image.open(io.BytesIO(results.annotated(photo)))
    for issue in issues:
        y = int(issue["bounding_box"][1] * 800)
        assert min(rendered.getpixel((123, y - 15))) < 150


def test_telegram_start_buttons(client, monkeypatch):
    from aiogram import Bot
    from aiogram.types import CallbackQuery, Message, Update
    from aiogram.fsm.storage.memory import MemoryStorage
    from unittest.mock import AsyncMock
    from db import TelegramGroup
    from telegram_welcome import DESCRIPTION, SHORT, welcome

    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    import bot

    assert len(DESCRIPTION.encode("utf-16-le")) // 2 <= 512
    assert "រថយន្ត និងទូកុងតឺន័រ" in SHORT["km"]
    for text in (DESCRIPTION, welcome("km", True), welcome("km", False)):
        assert "រថយន្ត និងទូកុងតឺន័រ" in text
        assert text.count("ហាមផ្ញើរូបភាពមិនសមរម្យ") == 1
        assert "ទទួលខុសត្រូវ" in text
    assert "ក្រុមត្រួតពិនិត្យ" not in welcome("km", False)
    assert "inappropriate" in welcome("en", True) and "responsible" in welcome("en", False)
    assert all(len(value) <= 120 for value in SHORT.values())
    with Session.begin() as db:
        db.add(TelegramGroup(id=1, bot=11, chat=-123, title="Fleet", enabled=True, alerts=True))
    monkeypatch.setattr(bot.dp.fsm, "storage", MemoryStorage())
    reply, edit, ack = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(Message, "answer", reply)
    monkeypatch.setattr(Message, "edit_text", edit)
    monkeypatch.setattr(CallbackQuery, "answer", ack)

    def buttons(mock):
        rows = mock.await_args.kwargs["reply_markup"].inline_keyboard
        return {b.callback_data: b.text for row in rows for b in row}

    async def scenario():
        async with Bot(token="11:" + "a" * 35) as tg:
            sender = dict(id=22, first_name="Test", is_bot=False)
            msg = dict(message_id=1, date=1700000000, chat=dict(id=22, type="private"))
            msg["from"] = sender
            await bot.dp.feed_update(tg, Update.model_validate(dict(update_id=1, message=dict(msg, text="/start"))))
            reply.assert_awaited_once()
            assert reply.await_args.args[0] == welcome("km", True)
            assert buttons(reply) == {"menu:inspect": "📷 ចាប់ផ្ដើមពិនិត្យ",
                                      "menu:history": "📋 មើលប្រវត្តិ", "menu:language": "🌐 ប្ដូរភាសា"}
            msg["from"] = dict(id=11, first_name="Bot", is_bot=True)
            async def tap(action, actor=sender):
                query = dict(id=action, message=msg, chat_instance="one", data="menu:" + action)
                query["from"] = actor
                await bot.dp.feed_update(tg, Update.model_validate(dict(update_id=2, callback_query=query)))
            await tap("history", dict(sender, id=33))
            assert reply.await_count == 1
            await tap("history")
            assert "មិនទាន់មាន" in reply.await_args.args[0]
            await tap("inspect")
            assert "ផ្ញើរូបថត" in reply.await_args.args[0]
            await tap("language")
            assert set(buttons(edit)) == {"menu:km", "menu:en"}
            await tap("en")
            assert "Start inspection" in buttons(edit)["menu:inspect"]
            await tap("history")
            assert "No inspections" in reply.await_args.args[0]
            await tap("language")
            await tap("km")
            assert edit.await_args.args[0] == welcome("km", True)
            assert ack.await_count == 8

    asyncio.run(scenario())


def test_group_reference_and_sender_link_without_copy_buttons():
    import json
    from db import Photo
    from telegram_group import group_fields

    item = Inspection(id=75, created=1797913904)
    photo = Photo(telegram_language="km", result=dict(vehicle_type="CONTAINER", damages=[]))
    user = User(telegram_name="Tim 🚛 & <team>", telegram_username="example", telegram="123456789")
    data = group_fields(item, photo, user, None)
    assert data["caption"].splitlines()[:2] == ["#INS/26-000075", "👤 អ្នកផ្ញើ · Tim 🚛 & <team>"]
    code, link = json.loads(data["caption_entities"])
    assert code == {"type": "code", "offset": 0, "length": 14}
    assert link["type"] == "text_link" and link["url"] == "https://t.me/example"
    start = 2 * link["offset"]
    assert data["caption"].encode("utf-16-le")[start:start + 2*link["length"]].decode("utf-16-le") == user.telegram_name
    assert "reply_markup" not in data
    viewer = {"inline_keyboard": [[{"text": "Quick View", "url": "https://example.org/view"}]]}
    assert json.loads(group_fields(item, photo, user, viewer)["reply_markup"]) == viewer
    assert "123456789" not in str(data)
    user.telegram_name = "នេត ទឹម"
    user.telegram_username = "@example"
    photo.telegram_language = "en"
    data = group_fields(item, photo, user, None)
    link = json.loads(data["caption_entities"])[1]
    assert link["url"] == "https://t.me/example"
    assert link["offset"] == len("#INS/26-000075\n👤 Sender · ".encode("utf-16-le")) // 2
    user.telegram_username = "bad/link"
    assert json.loads(group_fields(item, photo, user, None)["caption_entities"]) == [code]
    user.telegram_username = user.telegram_name = None
    data = group_fields(item, photo, user, None)
    assert "reply_markup" not in data
    assert "123456789" not in str(data)


@pytest.mark.parametrize("mixed", [False, True])
def test_telegram_screening_delivery(client, monkeypatch, mixed):
    import httpx, json
    import jobs, telegram_group, telegram_results, telegram_actions, routing
    from db import Photo, TelegramGroup, GroupDelivery, Attempt
    from telegram_screening import WARNINGS

    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", "https://example.org")
    monkeypatch.setattr(jobs, "configuration", lambda db: (True, "123:fake", None, "test"))
    monkeypatch.setattr(telegram_group, "configuration", jobs.configuration)
    monkeypatch.setattr(telegram_actions, "settings", lambda db: dict(good=True, bad=True, retry=True))
    monkeypatch.setattr(telegram_group, "schedule", jobs.group_send.run)
    with Session.begin() as db:
        db.add(TelegramGroup(id=1, bot=123, chat=-321, title="Fleet", enabled=True, alerts=True))
        db.get(User, 1).telegram = "777"
    config = dict(name="mock", adapter="Compatible", model="vision",
                  endpoint="https://api.openai.com/v1/test")
    assert client.post("/api/providers", json=config).is_success

    valid = dict(vehicle_type="TRUCK", components=[], damages=[])
    responses = [dict(valid, screen="inappropriate"), {"screen": "unrelated"}, valid]
    if mixed:
        responses.append(dict(valid, screen="allow"))
    images = []
    for i in range(len(responses)):
        buf = io.BytesIO()
        Image.new("RGB", (300, 300), (i*60, 0, 0)).save(buf, "JPEG")
        images.append(buf.getvalue())
    with Session() as db:
        item = workflow.submit(db, db.get(User, 1), images, "FAST", "album", source="telegram",
                               telegram_messages=list(range(1, len(images)+1)), telegram_bot_id=123,
                               telegram_language="en" if mixed else "km")

    def provider(req):
        prompt = json.loads(req.content)["messages"][0]["content"][0]["text"]
        assert "inappropriate" in prompt and "unrelated" in prompt
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(responses.pop(0))}}]})

    calls = []
    def post(url, data, files, **kw):
        calls.append((url.split("/")[-1], data, files))
        return httpx.Response(200, json=dict(ok=True, result=dict(message_id=77)))

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(provider), **kw))
    monkeypatch.setattr(telegram_results.telegram_client(), "post", post)
    run(item.id)
    jobs.notify.run(item.id, item.run)
    jobs.notify.run(item.id, item.run)
    assert not responses
    with Session() as db:
        assert db.get(Inspection, item.id).status == ("PARTIAL" if mixed else "FAILED")
        assert db.query(Attempt).count() == len(images)
        assert routing.route(db, "FAST", routing.settings(db))
        assert not telegram_group.pending(db)
        blocked = db.query(Photo).filter(Photo.error.isnot(None)).all()
        assert {p.error for p in blocked} == set(WARNINGS)
        for p in blocked:
            row = db.get(GroupDelivery, p.id)
            assert not p.result and row.due is None and not row.attempts
            telegram_group.deliver(p.id, recover_skipped=True)
        assert len(workflow.report(db, db.get(Inspection, item.id), True)["photos"]) == int(mixed)
    warnings = [(data, files) for method, data, files in calls if method == "sendMessage"]
    assert len(calls) == 4 + 2 * mixed and len(warnings) == 3
    alerts = [(data, files) for method, data, files in calls
              if method == "sendPhoto" and "reply_markup" not in data]
    assert len(alerts) == 1
    alert, upload = alerts[0]
    assert str(alert["chat_id"]) == "-321" and "ការព្រមាន" in alert["caption"]
    assert item.ref() in alert["caption"] and "អ្នកផ្ញើ" in alert["caption"]
    # Provider calls may run out of upload order. Compare against the actual verdict.
    unrelated = next(p for p in blocked if p.error == "UnrelatedPhoto")
    assert upload["photo"][1] == telegram_results.annotated(unrelated)
    for data, files in warnings:
        assert str(data["chat_id"]) == "777" and "សូមផ្ញើ" in data["text"]
        assert not files and "reply_markup" not in data
    assert {d["text"].splitlines()[0] for d, _ in warnings} == set(WARNINGS.values())
    if mixed:
        photos = [data for method, data, files in calls if method == "sendPhoto" and files and "reply_markup" in data]
        assert sorted(str(d["chat_id"]) for d in photos) == ["-321", "777"]
        guest = TestClient(main.app)
        path = "/api/public/inspection"
        for data in photos:
            buttons = json.loads(data["reply_markup"])["inline_keyboard"]
            url = next(b["url"] for row in buttons for b in row if "url" in b)
            guest.headers["x-report"] = url.split("#view=")[1]
            album = guest.get(path).json()
            assert album["photo_ids"] == [album["selected"]]
            for p in blocked:
                for suffix in ("", "?image=original", "?image=annotated"):
                    assert guest.get(path+"/photos/"+p.id+suffix).status_code == 404


@pytest.mark.parametrize("switch", [True, False])
def test_resume_rate_limited_album(client, monkeypatch, switch):
    monkeypatch.setenv("AI_MAX_RETRIES", "2")
    import httpx, json, telegram_group
    from db import VisionWait, Photo, TelegramGroup, Attempt, now

    config = dict(name="test", model="model-a", adapter="Compatible",
                  endpoint="https://api.openai.com/v1/test")
    assert client.post("/api/providers", json=config).is_success
    with Session.begin() as db:
        db.get(User, 1).telegram = "777"
        db.add(TelegramGroup(id=1, bot=123, chat=-321, title="Fleet", enabled=True, alerts=True))
    images = []
    for color in ("white", "black"):
        buf = io.BytesIO()
        Image.new("RGB", (200, 200), color).save(buf, "JPEG")
        images.append(buf.getvalue())
    sent = []
    monkeypatch.setattr(telegram_group, "schedule", sent.append)
    with Session() as db:
        item = workflow.submit(db, db.get(User, 1), images, "FAST", "album", source="telegram",
                               telegram_messages=[1, 2], telegram_bot_id=123)
    calls = []

    def post(req):
        body = json.loads(req.content)
        calls.append(body["model"])
        if len(calls) == 2:
            return httpx.Response(429, headers={"retry-after": "6564"})
        value = dict(screen="allow", vehicle_type="CONTAINER", damages=[], components=[])
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content=json.dumps(value)))]))

    async def no_redis(*args):
        return 0

    monkeypatch.setattr(vision, "cooldown", no_redis)
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(post), **kw))
    run(item.id)
    run(item.id)
    assert calls == ["model-a", "model-a"] and not sent
    with Session.begin() as db:
        assert db.get(Inspection, item.id).status == "AI_QUEUED"
        wait = db.query(VisionWait).one()
        assert wait.due >= now() + 6550 and wait.used == 1
        if switch:
            db.query(Provider).one().model = "model-b"
        else:
            wait.due = now() - 1
    run(item.id)
    run(item.id)
    assert calls == ["model-a", "model-a", "model-b" if switch else "model-a"]
    with Session() as db:
        assert db.get(Inspection, item.id).status == "AI_COMPLETED"
        assert not db.query(VisionWait).count() and db.query(Attempt).count() == 3
        assert len(sent) == 2 and set(sent) == {p.id for p in db.query(Photo)}


def test_staggered_retry_and_receipt_edit(client, monkeypatch):
    from db import Photo, VisionWait, TelegramConfirmation, now
    import jobs, telegram_results, httpx

    p = Provider(name="primary", model="test", adapter="Compatible", enabled=True,
                 endpoint="https://api.openai.com/v1/test", modes=["FAST"])
    ids = []
    with Session.begin() as db:
        db.add(p)
        db.get(User, 1).telegram = "777"
        db.flush()
        for n in range(2):
            item = Inspection(owner=1, source="telegram", status="AI_QUEUED",
                              changed=now()-60, mode="FAST")
            db.add(item)
            db.flush()
            ids.append(item.id)
            photo = Photo(inspection=item.id, source="telegram", sha=str(n))
            db.add(photo)
            db.flush()
            db.add(VisionWait(photo=photo.id, route=vision.route_key(p), due=now()+3600, used=1))
            db.add(TelegramConfirmation(inspection=item.id, chat_id=777, bot_id=123, message_id=10+n))
    monkeypatch.setattr(jobs, "configuration", lambda db: (True,"123:fake",None,"test"))
    sent = []
    def edit(url, data, **kw):
        assert url.endswith("/editMessageText")
        sent.append(data)
        return httpx.Response(200, json={"ok": True, "result": dict(message_id=11, chat={"id":777}, text=data["text"])})
    monkeypatch.setattr(telegram_results.telegram_client(),"post",edit)
    with Session.begin() as db:
        assert jobs.queued_inspections(db) == []
        item = db.get(Inspection, ids[1])
        assert jobs.update_wait_receipt(db, item)
        assert sent[0]["message_id"] == 11 and "ម៉ោងកម្ពុជា" in sent[0]["text"]
        assert item.ref() in sent[0]["text"]
        db.query(VisionWait).update({"due":now()-1})
        assert [i for i, run in jobs.queued_inspections(db)] == [ids[0]]
        assert not jobs.update_wait_receipt(db,item)
        assert len(sent) == 1


def test_model_catalog(client, monkeypatch):
    import httpx

    endpoint = "http://gateway.test/v1/chat/completions"
    monkeypatch.setenv("AI_HTTP_GATEWAY_ENDPOINT", endpoint)
    data = dict(adapter="Compatible", endpoint=endpoint)
    saved = client.post("/api/providers", json=dict(data, name="catalog", key="saved-secret", model="old"))
    assert saved.is_success
    path = "/api/providers/models?id=" + str(saved.json()["id"])
    assert TestClient(main.app).post(path, json=data).status_code in (401, 403)
    calls = []

    def respond(req):
        calls.append((req.method, str(req.url), req.headers["authorization"]))
        if len(calls) == 2:
            return httpx.Response(401, text="private provider error")
        return httpx.Response(200, json={"data": [{"id":"z","input_modalities":["text","image"]}, {"id":"A"}, {"id":"A"}, {}, {"id":"x"*151}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(respond), **kw))
    resp = client.post(path, json=data)
    assert resp.json() == {"models":["A","z"],"vision":["z"]}
    assert calls == [("GET", "http://gateway.test/v1/models", "Bearer saved-secret")]
    assert client.post(path, json=dict(data, endpoint="http://gateway.test/v1/models")).status_code == 422
    assert client.post(path, json=dict(data, endpoint="https://api.openai.com/v1/chat/completions")).status_code == 422
    assert len(calls) == 1
    resp = client.post("/api/providers/models", json=dict(data, key="new-key"))
    assert resp.status_code == 422 and "private provider error" not in resp.text
    assert calls[-1][-1] == "Bearer new-key"
    assert client.get("/api/providers").json()[0]["model"] == "old"


def test_vision_catalog_flags():
    from model_catalog import supports_images
    assert supports_images({"architecture":{"input_modalities":["image","text"]}})
    assert supports_images({"capabilities":{"vision":True}})
    assert supports_images({"capabilities":["vision"]})
    assert not supports_images({"id":"vision", "output_modalities":["image"]})
    assert not supports_images({"input_modalities":["text"],"capabilities":{"vision":True}})
    assert not supports_images({"capabilities":{"vision":False}})


def test_unsaved_model_probe(client, monkeypatch):
    import httpx
    endpoint = "https://api.openai.com/v1/chat/completions"
    data = dict(adapter="Compatible", endpoint=endpoint, model="original", key="saved-secret")
    saved = client.post("/api/providers", json=dict(data, name="draft-test"))
    pid = saved.json()["id"]
    path = "/api/providers/test-model?id=" + str(pid)
    draft = dict(data, key="", model="unsaved", mode="STANDARD")
    assert TestClient(main.app).post(path, json=draft).status_code in (401, 403)
    calls = []

    async def probe(c, p, image, mode):
        from db import cipher
        import base64
        assert Image.open(io.BytesIO(base64.b64decode(image))).size == (256,256)
        calls.append((p.model, mode, cipher().decrypt(p.secret.encode()).decode()))
        if p.model == "invalid":
            raise ValueError("secret")

    monkeypatch.setattr(main, "vision_request", probe)
    assert "duration_ms" in client.post(path, json=draft).json()
    assert client.post(path, json=dict(draft, endpoint="https://openrouter.ai/api/v1/chat/completions")).status_code == 422
    assert client.post("/api/providers/test-model", json=dict(draft, key="temp")).is_success
    assert calls == [("unsaved","STANDARD","saved-secret"), ("unsaved","STANDARD","temp")]
    bad = client.post(path, json=dict(draft, model="invalid"))
    assert bad.status_code == 422 and "secret" not in bad.text
    assert [p["model"] for p in client.get("/api/providers").json()] == ["original"]
    assert client.post("/api/providers/test-model",json=dict(draft,adapter="Fake")).status_code == 422


def test_admin_delete_selected(client):
    from db import (Photo, Repair, RepairImage, Event, Share, Export, Attempt, GroupDelivery,
                    TelegramTiming, VisionWait, Revision, Notice, storage, now)
    path = "/api/inspections/delete-selected"
    first, second, keep = [upload(client) for _ in range(3)]
    with Session.begin() as db:
        photo = db.query(Photo).filter_by(inspection=first).one()
        pid = photo.id
        other = db.query(Photo).filter_by(inspection=keep).one().id
        repair = Repair(inspection=first)
        db.add(repair)
        db.flush()
        image = RepairImage(repair=repair.id, owner=1)
        job = Export(inspection=first, owner=1, status="ready")
        db.add_all([image, job, Attempt(photo=pid, outcome="ok"),
                    Revision(photo=pid, actor=1), Share(id="example", inspection=first, expires=now()+100),
                    GroupDelivery(photo=pid, revision="rev", sender=1),
                    TelegramTiming(photo=pid, run="r", received_ms=10),
                    VisionWait(photo=pid, route="test", due=now()+500, used=1)])
        db.flush()
        files = [storage / image.id, storage / (job.id + ".pdf")]
        for f in files:
            f.write_bytes(b"fixture")
    response = client.post(path, json={"ids":[first, second, first]})
    assert response.json() == {"trashed":2}
    trash = "/api/admin/trash"
    assert all(f.exists() for f in [*files, storage / pid])
    assert client.get("/api/inspections").json()["total"] == 1
    assert [i["id"] for i in client.get("/api/admin/monitor").json()["items"]] == [keep]
    assert client.get(f"/api/inspections/{first}").status_code == 404
    page = client.get(trash).json()
    assert page["total"] == 2 and {i["id"] for i in page["items"]} == {first, second}
    assert page["items"][0]["deleted_by"] == "admin@example.org"
    with Session() as db:
        assert db.get(Inspection, first) is None
        assert db.query(Share).count() == 0
    for action in ("/purge", "/restore"):
        assert client.post(trash + action, json={"ids":[first, keep]}).status_code == 409
    assert client.post(trash + "/restore", json={"ids":[first]}).json() == {"restored":1}
    assert client.get(f"/api/inspections/{first}").status_code == 200
    assert client.get(trash).json()["total"] == 1
    assert client.get("/api/inspections").json()["total"] == 2
    assert first in [i["id"] for i in client.get("/api/admin/monitor").json()["items"]]
    assert client.post(trash + "/purge", json={"ids":[first]}).status_code == 409
    assert client.post(path, json={"ids":[first]}).status_code == 200
    response = client.post(trash + "/purge", json={"ids":[first, second]})
    assert response.json() == {"deleted":2, "cleanup_failed":0}
    assert client.get(trash).json()["total"] == 0
    assert client.post(trash + "/restore", json={"ids":[first]}).status_code == 409
    assert all(not f.exists() for f in [*files, storage / pid])
    assert (storage / other).exists()
    assert [i["id"] for i in client.get("/api/inspections").json()["items"]] == [keep]
    assert [i["id"] for i in client.get("/api/admin/monitor").json()["items"]] == [keep]
    assert client.get(f"/api/inspections/{first}").status_code == 404
    with Session() as db:
        for model in (Repair, RepairImage, Export, Share, GroupDelivery, VisionWait,
                      Revision, Attempt, TelegramTiming):
            assert db.query(model).count() == 0
        assert db.query(Notice).filter(Notice.inspection.in_([first,second])).count() == 0
        assert db.query(Event).filter_by(action="Deleted inspection", actor=1).count() == 2


def test_delete_selection_guardrails(client):
    from db import Photo, storage, Export
    path = "/api/inspections/delete-selected"
    a, b = upload(client), upload(client)
    with Session.begin() as db:
        db.add(User(role="inspector", email="inspector@example.org",
                    password=passwords.hash("test-only-long")))
        pid = db.query(Photo).filter_by(inspection=a).one().id
    inspector = sign("inspector")
    assert inspector.get("/api/admin/trash").status_code == 403
    assert inspector.put("/api/admin/trash/retention", json={"enabled": True}).status_code == 403
    for route in (path, "/api/admin/trash/purge", "/api/admin/trash/restore"):
        assert inspector.post(route, json={"ids":[a]}).status_code == 403
        assert client.post(route, json={"ids":[a]}, headers={"x-csrf":"bad"}).status_code == 403
    for ids in ([], [True], [0], [a]*51):
        assert client.post(path, json={"ids":ids}).status_code == 422
    assert client.post(path, json={"ids":[a,999999]}).status_code == 409
    with Session.begin() as db:
        db.get(Inspection,b).status="AI_PROCESSING"
    assert client.post(path, json={"ids":[a,b]}).status_code == 409
    with Session.begin() as db:
        db.get(Inspection,b).status="AI_COMPLETED"
        db.add(Export(inspection=b,owner=1,status="processing"))
    assert client.post(path, json={"ids":[a,b]}).status_code == 409
    assert (storage / pid).exists() and client.get("/api/inspections").json()["total"] == 2


def test_trash_visibility_and_resume(client):
    from db import Notice, Photo, Event
    iid = upload(client)
    with Session.begin() as db:
        item = db.get(Inspection, iid)
        pid = db.query(Photo.id).filter_by(inspection=iid).scalar()
        db.add(Notice(owner=1, inspection=iid, message="Trash visibility test"))
    url = f"/api/photos/{pid}?thumbnail=true"
    assert client.get(url).status_code == 200
    assert client.post("/api/inspections/delete-selected", json={"ids":[iid]}).is_success
    assert client.get(url).status_code == 404
    assert client.get("/api/admin/monitor").json()["today"] == 0
    assert client.get("/api/notices/history").json()["items"] == []
    with Session() as db:
        assert pipeline.locked(db, iid, item.run) is None
    assert client.post("/api/admin/trash/restore", json={"ids":[iid]}).is_success
    assert client.get(url).status_code == 200
    assert client.get("/api/admin/monitor").json()["today"] == 1
    assert client.get("/api/notices/history").json()["items"]
    with Session() as db:
        assert pipeline.locked(db, iid, item.run).status == item.status
        assert db.query(Event).filter_by(action="Restored inspection", inspection=iid).count() == 1


def test_trash_retention(client, monkeypatch):
    import inspection_delete
    import jobs
    from db import Event, Photo, storage, now

    stamp = now()
    monkeypatch.setattr(inspection_delete, "now", lambda: stamp)
    path = "/api/admin/trash"
    config = path + "/retention"
    a, b, active = [upload(client) for _ in range(3)]
    with Session() as db:
        pid = db.query(Photo.id).filter_by(inspection=a).scalar()
    assert client.post("/api/inspections/delete-selected", json={"ids": [a, b]}).is_success
    page = client.get(path).json()
    assert not page["auto_delete"] and page["items"][0]["days_left"] is None
    assert client.put(config, json={"enabled": "true"}).status_code == 422
    assert client.put(config, json={"enabled": True}, headers={"x-csrf":"wrong"}).status_code == 403
    assert client.put(config, json={"enabled": True}).is_success
    page = client.get(path).json()
    assert page["auto_delete"] and page["items"][0]["days_left"] == 30
    assert page["items"][0]["purge_at"] == stamp + 30 * 86400
    stamp += 30 * 86400 - 1
    assert client.get(path).json()["items"][0]["days_left"] == 1
    assert jobs.cleanup_trash() == 0
    assert client.post(path + "/restore", json={"ids": [b]}).is_success
    assert client.post("/api/inspections/delete-selected", json={"ids": [b]}).is_success
    stamp += 1
    rows = {r["id"]: r for r in client.get(path).json()["items"]}
    assert rows[a]["days_left"] == 0 and rows[b]["days_left"] == 30
    assert client.put(config, json={"enabled": False}).is_success
    assert jobs.cleanup_trash() == 0 and (storage / pid).exists()
    assert client.put(config, json={"enabled": True}).is_success
    assert jobs.app.conf.beat_schedule["cleanup-trash"]["task"] == jobs.cleanup_trash.name
    assert jobs.cleanup_trash() == 1
    assert jobs.cleanup_trash() == 0
    assert not (storage / pid).exists()
    assert [r["id"] for r in client.get(path).json()["items"]] == [b]
    assert client.get(f"/api/inspections/{active}").is_success
    with Session() as db:
        assert db.query(Event).filter_by(action="Expired after 30 days in Trash", actor=None).count() == 1
        assert db.query(Event).filter_by(action="Enabled 30-day Trash cleanup", actor=1).count() == 2


def test_three_day_trash_reminders(client, monkeypatch):
    import inspection_delete
    import jobs
    from db import Notice, now

    stamp = now()
    monkeypatch.setattr(inspection_delete, "now", lambda: stamp)
    trash = "/api/admin/trash"
    config = trash + "/retention"
    history = "/api/notices/history"
    a, b = upload(client), upload(client)
    with Session.begin() as db:
        for name, role in (("second", "administrator"), ("inactive", "admin"), ("viewer", "viewer")):
            db.add(User(email=name+"@example.org", password=db.get(User, 1).password,
                        role=role, active=name != "inactive"))
    assert client.post("/api/inspections/delete-selected", json={"ids": [a,b]}).is_success
    assert client.put(config, json={"enabled": True}).is_success
    stamp += 27 * 86400 - 1
    jobs.cleanup_trash()
    assert not client.get("/api/notices").json()
    stamp += 1
    jobs.cleanup_trash()
    notices = client.get(history+"?group=updates").json()
    assert notices["unread"] == 2
    assert {n["inspection"] for n in notices["items"]} == {a,b}
    for n in notices["items"]:
        assert n["message"].startswith("Trash · INS/")
        assert n["message"].endswith(str(stamp + 3 * 86400))
    assert not client.get(history+"?group=uploads").json()["items"]
    assert [r["id"] for r in client.get(trash+f"?inspection={a}").json()["items"]] == [a]
    assert len(sign("second").get("/api/notices").json()) == 2
    assert not sign("viewer").get("/api/notices").json()
    assert client.post("/api/notices/read-all?through="+str(notices["items"][0]["id"])).json()["marked"] == 2
    jobs.cleanup_trash()
    assert not client.get("/api/notices").json()
    with Session() as db:
        assert db.query(Notice).filter(Notice.message.startswith("Trash · ")).count() == 4
    assert client.put(config, json={"enabled":False}).is_success
    assert not client.get(history).json()["items"]
    assert client.put(config, json={"enabled":True}).is_success
    jobs.cleanup_trash()
    assert not client.get("/api/notices").json()
    assert client.post(trash+"/restore", json={"ids":[a]}).is_success
    assert client.post(trash+"/purge", json={"ids":[b]}).is_success
    assert not client.get(history+"?q=Trash").json()["items"]
    assert client.post("/api/inspections/delete-selected", json={"ids":[a]}).is_success
    stamp += 28 * 86400
    jobs.cleanup_trash()
    assert len(client.get("/api/notices").json()) == 1

def test_public_http_quick_view_requires_exact_origin(monkeypatch):
    import quick_view
    origin = "http://1.1.1.1:8087"
    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", origin)
    monkeypatch.delenv("TELEGRAM_QUICK_VIEW_HTTP_ORIGIN", raising=False)
    assert not quick_view.base_url()
    monkeypatch.setenv("TELEGRAM_QUICK_VIEW_HTTP_ORIGIN", origin)
    assert quick_view.base_url() == origin
    for other in (origin + "/path", origin + "?x=1", origin + "#fragment",
                  origin.replace("8087", "8088"), origin.replace("1.1.1.1", "1.0.0.1"),
                  origin.replace("//", "//user@")):
        monkeypatch.setenv("TELEGRAM_QUICK_VIEW_URL", other)
        assert not quick_view.base_url()
