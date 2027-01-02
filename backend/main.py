from cryptography.fernet import InvalidToken
import driver_advice
from inspection_delete import TRASH_NOTICE, RetentionSetting, Selection, change_selection, set_retention, trash_page
from model_catalog import CatalogRequest, ModelTest, catalog_key, load_models
from vision import cooldown, GatewayThrottle, retry_after
import sign_in
from telegram_config import configuration, verify_bot
import telegram_actions
import telegram_group
import quick_view
from telegram_screening import shareable
import monitor
import browser_push
from db import PushDevice, TelegramTiming
from db import TelegramConfig, uid
from db import Reset
from datetime import date
from db import Revision
from db import Assignment, RepairImage, Notice, Export
from workflow import validate
from routing import settings, Settings, UploadLimit, VideoLimits
from db import Policy, TrashSettings
import io
import csv
import json
import secrets
import time
from typing import Literal
from fastapi import (
    FastAPI,
    Depends,
    Request,
    Response,
    HTTPException,
    UploadFile,
    Form,
    Query,
)
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text, func
from sqlalchemy.exc import IntegrityError
from argon2.exceptions import VerificationError
from redis import Redis
from redis.exceptions import RedisError
from pydantic import BaseModel, Field
from PIL import Image, ImageOps
import httpx
from db import (
    Session,
    User,
    Login,
    Inspection,
    Vehicle,
    Provider,
    Attempt,
    Photo,
    Repair,
    Event,
    Share,
    now,
    env,
    storage,
    public,
    digest,
    cipher,
    passwords,
    audit,
    catalog,
)
from workflow import (
    signature,
    require,
    move,
    scope,
    queue,
    dispatch,
    report,
    submit,
    summary,
    share,
    ROLES,
    ADMINS,
    EDITORS,
    REVIEWERS,
)
from vision import Config, Finding, check_url, request as vision_request

app = FastAPI(
    title="SV AI Damage Inspector",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
cache = Redis.from_url(
    env.get("REDIS_URL", "redis://Redis-On-Mac:6379/0"),
    socket_connect_timeout=2,
    socket_timeout=2,
)


def session():
    with Session() as db:
        yield db


DB = Depends(session)


@app.exception_handler(IntegrityError)
async def duplicate(req, exc):
    return JSONResponse({"detail": "Duplicate or conflicting record"}, 409)


@app.exception_handler(RedisError)
async def unavailable(req, exc):
    return JSONResponse({"detail": "Redis unavailable"}, 503)


@app.get("/api/health")
def health(db=DB):
    try:
        db.execute(text("SELECT 1 FROM users LIMIT 1"))
        cache.ping()
        cipher()
    except Exception:
        raise HTTPException(503, "Check MySQL migrations, Redis and encryption key")
    return {"mysql": "ok", "redis": "ok"}


@app.get("/health/redis")
def redis_health():
    cache.ping()
    return {"redis": "ok"}


def current(req: Request, db=DB):
    login = db.get(Login, digest(req.cookies.get("sv", "")))
    require(login and not login.expired(), "Sign in required", 401)
    if req.method not in ("GET", "HEAD"):
        require(secrets.compare_digest(req.headers.get("x-csrf", ""), login.csrf))
    user = db.get(User, login.user)
    require(user.active and user.role != "telegram")
    req.state.login = login
    return user


ME = Depends(current)


def admin(user=ME):
    require(user.role in ADMINS)
    return user


ADMIN = Depends(admin)


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=190)
    password: str = Field(min_length=12, max_length=256)


class SignIn(Credentials):
    remember: bool = Field(default=False, strict=True)


# Unknown and disabled accounts still perform the same password verification.
DUMMY_PASSWORD = passwords.hash(secrets.token_urlsafe(32))


@app.post("/api/login")
def login(data: SignIn, req: Request, res: Response, db=DB):
    email = data.email.strip().lower()
    reservation = sign_in.reserve(cache, email, req)
    user = (
        db.query(User)
        .filter_by(email=email, active=True)
        .filter(User.role != "telegram")
        .first()
    )
    try:
        valid = passwords.verify(user.password if user else DUMMY_PASSWORD, data.password)
    except VerificationError:
        valid = False
    require(user and valid, "Invalid credentials", 401)
    sign_in.release(cache, reservation)
    token = secrets.token_urlsafe(32)
    db.query(Login).filter(Login.expires < now()).delete()
    db.add(
        Login(
            id=digest(token),
            user=user.id,
            expires=None if data.remember else now() + sign_in.SESSION_SECONDS,
            csrf=secrets.token_hex(24),
        )
    )
    audit(db, user, "Sign in")
    db.commit()
    sign_in.set_cookie(res, token, data.remember)
    return {"ok": True}


@app.get("/api/me")
def me(req: Request, res: Response, user=ME, db=DB):
    if req.state.login.expires is None:
        sign_in.set_cookie(res, req.cookies["sv"], True)
    return dict(
        public(user, "password"),
        csrf=req.state.login.csrf,
        default_mode=settings(db).default_mode,
        upload_limit=settings(db).upload_limit,
    )


@app.post("/api/logout")
def logout(req: Request, res: Response, user=ME, db=DB):
    db.delete(req.state.login)
    db.commit()
    res.delete_cookie("sv")
    return {"ok": True}


class NewUser(Credentials):
    role: str
    department: str = Field(default="", max_length=80)


@app.get("/api/users")
def users(user=ADMIN, db=DB):
    return [
        public(u, "password") for u in db.query(User).filter(User.role != "telegram")
    ]


@app.post("/api/users")
def create_user(data: NewUser, user=ADMIN, db=DB):
    require(data.role in ROLES and (user.role == "admin" or data.role not in ADMINS))
    row = User(
        email=data.email.strip().lower(),
        password=passwords.hash(data.password),
        role=data.role,
        department=data.department,
    )
    db.add(row)
    audit(db, user, "Created user", note=row.email)
    db.commit()
    return public(row, "password")


@app.post("/api/users/{id}/toggle")
def toggle(id: int, user=ADMIN, db=DB):
    target = db.get(User, id)
    require(
        target
        and target.role != "telegram"
        and target.id != user.id
        and (user.role == "admin" or target.role not in ADMINS)
    )
    target.active = not target.active
    db.query(Login).filter_by(user=id).delete()
    db.query(Reset).filter_by(owner=id).delete()
    audit(db, user, "User access changed", note=target.email)
    db.commit()
    return {"active": target.active}


@app.get("/api/providers")
def providers(user=ADMIN, db=DB):
    return [
        dict(public(p, "secret"), has_key=bool(p.secret))
        for p in db.query(Provider).order_by(Provider.priority)
    ]


@app.post("/api/providers")
def save_provider(data: Config, id: int | None = None, user=ADMIN, db=DB):
    try:
        check_url(data.endpoint, data.adapter)
    except ValueError as e:
        raise HTTPException(422, str(e))
    p = db.get(Provider, id) if id else Provider()
    require(p, "Provider not found", 404)
    if p.secret and p.endpoint != data.endpoint and not data.key:
        raise HTTPException(422, "Re-enter the key when changing endpoint")
    for k, v in data.model_dump(exclude={"key"}).items():
        setattr(p, k, v)
    if data.key:
        p.secret = cipher().encrypt(data.key.encode()).decode()
    db.add(p)
    audit(db, user, "Provider saved", note=p.name)
    db.commit()
    return {"id": p.id}


@app.post("/api/providers/models")
async def provider_models(data: CatalogRequest, id: int | None = None, user=ADMIN, db=DB):
    provider = db.get(Provider, id) if id is not None else None
    require(id is None or provider, "Provider not found", 404)
    return await load_models(data, provider)


@app.post("/api/providers/test-model")
async def test_draft_model(data: ModelTest, id: int | None = None, user=ADMIN, db=DB):
    saved = db.get(Provider, id) if id is not None else None
    require(id is None or saved, "Provider not found", 404)
    key = catalog_key(data, saved)
    draft = Provider(
        id=id, adapter=data.adapter, endpoint=data.endpoint, model=data.model,
        mapping=data.mapping, modes=[data.mode],
        secret=cipher().encrypt(key.encode()).decode() if key else None,
    )
    if saved:
        draft.requests_per_minute = saved.requests_per_minute
        draft.daily_micro_usd = saved.daily_micro_usd
        draft.estimated_micros = saved.estimated_micros
    return await probe_model(draft)


@app.post("/api/providers/{id}/test")
async def test_provider(id: int, user=ADMIN, db=DB):
    p = db.get(Provider, id)
    require(p, "Provider not found", 404)
    return await probe_model(p)


async def probe_model(p):
    import base64
    import math

    try:
        check_url(p.endpoint, p.adapter)
    except ValueError:
        raise HTTPException(422, "Enter an approved vision endpoint.") from None
    wait = await cooldown(p)
    if wait:
        raise HTTPException(503, f"Rate limited. Try again in {math.ceil(wait)} seconds.")
    buf = io.BytesIO()
    Image.new("RGB", (256, 256), "white").save(buf, "JPEG")
    start = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=45, trust_env=False) as client:
            await vision_request(
                client, p, base64.b64encode(buf.getvalue()).decode(), p.modes[0]
            )
    except (GatewayThrottle, httpx.HTTPStatusError) as exc:
        if isinstance(exc, GatewayThrottle) or exc.response.status_code == 429:
            seconds = exc.seconds if isinstance(exc, GatewayThrottle) else retry_after(exc.response.headers)
            await cooldown(p, seconds)
            raise HTTPException(503, f"Rate limited. Try again in {seconds} seconds.") from None
        raise HTTPException(422, f"Provider returned HTTP {exc.response.status_code}. Check the model, endpoint and key.") from None
    except Exception as e:
        raise HTTPException(422, "Vision test failed: " + type(e).__name__)
    return {"duration_ms": round((time.monotonic() - start) * 1000)}


@app.get("/api/audit")
def events(user=ADMIN, db=DB):
    return [public(e) for e in db.query(Event).order_by(Event.id.desc()).limit(300)]


@app.get("/api/metrics")
def metrics(user=ADMIN, db=DB):
    rows = db.query(
        Attempt.provider,
        Attempt.model,
        Attempt.outcome,
        func.count(),
        func.avg(Attempt.duration_ms),
    ).group_by(Attempt.provider, Attempt.model, Attempt.outcome)
    return [
        dict(provider=p, model=m, outcome=o, count=n, avg_ms=round(t))
        for p, m, o, n, t in rows
    ]


class Asset(BaseModel):
    number: str = Field(min_length=1, max_length=64)
    kind: Literal["TRUCK", "TRAILER", "CONTAINER"]
    department: str = Field(max_length=80, default="")
    active: bool = True


@app.get("/api/vehicles")
def vehicles(db=DB, user=ME):
    q = db.query(Vehicle)
    if user.role not in ADMINS:
        q = q.filter_by(department=user.department)
    return [public(v) for v in q.order_by(Vehicle.number)]


@app.post("/api/vehicles")
def save_vehicle(data: Asset, id: int | None = None, user=ADMIN, db=DB):
    v = db.get(Vehicle, id) if id else Vehicle()
    require(v and data.number.strip(), "Check vehicle number", 422)
    if id and (v.department != data.department or not data.active):
        db.query(Assignment).filter_by(vehicle=id, ended=None).update({"ended": now()})
    if data.kind == "CONTAINER":
        from comparison import valid_container

        require(
            valid_container(data.number),
            "Invalid ISO 6346 container identification",
            422,
        )
    v.number = data.number.strip().upper()
    v.kind, v.department, v.active = data.kind, data.department, data.active
    db.add(v)
    audit(db, user, "Vehicle saved", note=v.number)
    db.commit()
    return public(v)


@app.post("/api/inspections/delete-selected")
def remove_inspections(data: Selection, user=ADMIN, db=DB):
    return change_selection(db, user, data, "trash")


@app.get("/api/admin/trash")
def list_trash(page: int = Query(1, ge=1), inspection: int | None = Query(None, gt=0), user=ADMIN, db=DB):
    return trash_page(db, page, inspection)


@app.put("/api/admin/trash/retention")
def update_retention(data: RetentionSetting, user=ADMIN, db=DB):
    return set_retention(db, user, data.enabled)


@app.post("/api/admin/trash/restore")
def restore_inspections(data: Selection, user=ADMIN, db=DB):
    return change_selection(db, user, data, "restore")


@app.post("/api/admin/trash/purge")
def purge_inspections(data: Selection, user=ADMIN, db=DB):
    return change_selection(db, user, data, "purge")


@app.get("/api/inspections")
def listing(
    page: int = Query(1, ge=1),
    q: str = "",
    status: str = "",
    vehicle: int | None = None,
    user=ME,
    db=DB,
):
    base = scope(db, user)
    counts = dict(
        base.with_entities(Inspection.status, func.count())
        .group_by(Inspection.status)
        .all()
    )
    if status:
        base = base.filter_by(status=status)
    if vehicle:
        base = base.filter_by(vehicle=vehicle)
    admin = user.role in ADMINS
    if admin:
        base = base.outerjoin(
            User, (Inspection.owner == User.id) & (Inspection.source == "telegram")
        ).add_columns(User.telegram, User.telegram_name, User.telegram_username)
    if q:
        n = q.split("-")[-1]
        match = (
            Vehicle.number.contains(q, autoescape=True)
            | (Inspection.id == (int(n) if n.isdigit() and len(n) < 12 else -1))
            | Inspection.purpose.contains(q, autoescape=True)
        )
        term = q.strip().lstrip("@")
        if admin and term:
            match |= (
                User.telegram.contains(term, autoescape=True)
                | User.telegram_name.icontains(term, autoescape=True)
                | User.telegram_username.icontains(term, autoescape=True)
            )
        base = base.outerjoin(Vehicle, Inspection.vehicle == Vehicle.id).filter(match)
    items = []
    for row in base.order_by(Inspection.id.desc()).offset((page - 1) * 20).limit(20):
        if admin:
            item, telegram, name, username = row
            data = summary(db, item)
            if telegram:
                data["telegram_submitter"] = dict(
                    telegram=telegram, name=name, username=username
                )
        else:
            data = summary(db, row)
        data["photo_ids"] = []
        items.append(data)
    # Batch only the current user's visible page, without loading analysis JSON.
    images = {row["id"]: row["photo_ids"] for row in items}
    if images:
        for inspection, pid in (
            db.query(Photo.inspection, Photo.id)
            .filter(Photo.inspection.in_(list(images)))
            .order_by(
                Photo.inspection,
                Photo.telegram_message_id.is_(None),
                Photo.telegram_message_id,
                Photo.id,
            )
        ):
            images[inspection].append(pid)
    return dict(
        counts=counts,
        total=base.count(),
        items=items,
        ready=bool(db.query(Provider).filter_by(enabled=True).first()),
    )


def item_for(db, user, id, lock=False):
    q = scope(db, user).filter_by(id=id)
    row = (q.with_for_update() if lock else q).first()
    require(row, "Inspection not found", 404)
    return row


@app.post("/api/inspections")
def upload(
    req: Request,
    files: list[UploadFile],
    mode: str = Form("FAST"),
    purpose: str = Form("Quick scan"),
    vehicle: int | None = Form(None),
    existing: int | None = Form(None),
    user=ME,
    db=DB,
):
    item = item_for(db, user, existing, True) if existing else None
    require(
        len(files) <= settings(db).upload_limit and sum(f.size or 0 for f in files) <= 60 * 1024**2,
        f"Upload up to {settings(db).upload_limit} files and 60 MB",
        413,
    )
    return summary(
        db,
        submit(
            db,
            user,
            [f.file.read(12582913) for f in files],
            mode,
            purpose,
            vehicle,
            item=item,
            request_key=req.headers.get("idempotency-key"),
        ),
    )


@app.get("/api/inspections/{id}")
def detail(id: int, user=ME, db=DB):
    item = item_for(db, user, id)
    data = report(db, item)
    if item.vehicle:
        previous = (
            scope(db, user)
            .filter(
                Inspection.vehicle == item.vehicle,
                Inspection.id < id,
                Inspection.status.in_(
                    [
                        "APPROVED",
                        "CLOSED",
                        "REPAIR_REQUIRED",
                        "REPAIR_IN_PROGRESS",
                        "REPAIR_VERIFIED",
                    ]
                ),
            )
            .order_by(Inspection.id.desc())
            .first()
        )
        if previous:
            past = report(db, previous)
            from comparison import compare

            data["comparison"] = compare(data, past)
            data["previous"] = {
                "ref": previous.ref(),
                "created": previous.created,
                "findings": [
                    d
                    for p in past["photos"]
                    if p["result"]
                    for d in p["result"]["damages"]
                ],
            }
    return data


class Change(BaseModel):
    clear_driver: bool = Field(default=False, strict=True)
    status: str
    note: str = Field(default="", max_length=2000)
    technician: str = Field(default="", max_length=120)
    priority: Literal["NORMAL", "URGENT", "CRITICAL"] = "NORMAL"
    currency: Literal["USD", "KHR"] = "USD"
    cost_cents: int = Field(default=0, ge=0, le=10**12)


@app.post("/api/inspections/{id}/status")
def update(id: int, data: Change, user=ME, db=DB):
    item = item_for(db, user, id, True)
    status = data.status
    require(not data.clear_driver or status == "APPROVED", "Clear use during approval only", 422)
    if status == "SUBMITTED":
        require(user.role in EDITORS)
        queue(db, item, user)
    else:
        if status in ("CANCELLED", "PENDING_REVIEW"):
            require(user.role in EDITORS)
        elif status == "REPAIR_IN_PROGRESS":
            require(user.role in (*REVIEWERS, "technician"))
        else:
            require(
                user.role in REVIEWERS
                and status
                in (
                    "UNDER_REVIEW",
                    "APPROVED",
                    "REJECTED",
                    "REINSPECTION_REQUIRED",
                    "REPAIR_REQUIRED",
                    "REPAIR_VERIFIED",
                    "CLOSED",
                )
            )
        if status == "APPROVED":
            require(
                all(
                    p.result and all(d.get("verified") for d in p.result["damages"])
                    for p in db.query(Photo).filter_by(inspection=id)
                ),
                "Verify all findings and resolve image failures first",
                409,
            )
            if data.clear_driver:
                results = [p.result for p in db.query(Photo).filter_by(inspection=id)]
                require(driver_advice.can_clear(results),
                        "Resolve safety, quality and review issues before clearing container use", 409)
                audit(db, user, "Driver use cleared", item, "In-person inspection confirmed")
        move(db, item, status, user, data.note)
        if status == "REPAIR_REQUIRED":
            db.add(
                Repair(
                    inspection=id,
                    technician=data.technician,
                    notes=data.note,
                    estimated_cents=data.cost_cents,
                    currency=data.currency,
                    priority=data.priority,
                )
            )
        if status in ("REPAIR_IN_PROGRESS", "REPAIR_VERIFIED"):
            r = db.query(Repair).filter_by(inspection=id).one()
            require(
                r.currency == data.currency, "Use the original repair currency", 422
            )
            if status == "REPAIR_VERIFIED":
                r.verified_at = now()
            r.notes, r.updated, r.cost_cents = data.note, now(), data.cost_cents
            r.technician = data.technician or r.technician
    db.commit()
    if status == "SUBMITTED":
        dispatch(item)
    return summary(db, item)


@app.put("/api/photos/{pid}/findings")
def findings(pid: str, values: list[Finding], user=ME, db=DB):
    require(user.role in REVIEWERS and len(values) <= 100)
    p = db.get(Photo, pid)
    require(p, "Missing image", 404)
    item = item_for(db, user, p.inspection, True)
    require(item.status == "UNDER_REVIEW" and p.result, "Start review first", 409)
    allowed = set(catalog.get(p.result["vehicle_type"], {})) | {"UNKNOWN"}
    require(all(d.component_code in allowed for d in values), "Invalid component", 422)
    audit(
        db,
        user,
        "Verified findings",
        item,
        json.dumps({"photo": pid, "previous": p.result["damages"]})[:12000],
    )
    updated = [dict(d.model_dump(mode="json"), verified=True) for d in values]
    db.add(
        Revision(photo=pid, actor=user.id, before=p.result["damages"], after=updated)
    )
    p.result = dict(
        p.result,
        damages=updated,
    )
    db.commit()
    return {"ok": True}


@app.post("/api/inspections/{id}/share")
def sharing(id: int, user=ME, db=DB):
    require(user.role in REVIEWERS)
    item = item_for(db, user, id)
    url = share(db, item)
    audit(db, user, "Shared report", item)
    db.commit()
    return {"url": url}


@app.delete("/api/inspections/{id}/share")
def revoke(id: int, user=ME, db=DB):
    require(user.role in REVIEWERS)
    item = item_for(db, user, id)
    db.query(Share).filter_by(inspection=id).delete()
    audit(db, user, "Revoked links", item)
    db.commit()
    return {"ok": True}


def shared(db, token):
    nonce, _, mac = token.partition(".")
    require(
        mac.isascii() and secrets.compare_digest(signature(nonce), mac),
        "Invalid link",
        404,
    )
    link = db.get(Share, digest(token))
    require(link and link.expires > now(), "Link expired or revoked", 404)
    item = db.get(Inspection, link.inspection)
    require(item, "Link expired or revoked", 404)
    return item


@app.get("/api/shared")
def read_share(req: Request, db=DB):
    return report(db, shared(db, req.headers.get("x-report", "")), True)


@app.get("/api/public/inspection")
def public_inspection(req: Request, response: Response, db=DB):
    item, selected = quick_view.resolve(db, req.headers.get("x-report", ""))
    response.headers["Cache-Control"] = "private, no-store"
    photos = db.query(Photo).filter_by(inspection=item.id).order_by(Photo.telegram_message_id, Photo.id)
    ids = [photo.id for photo in photos if shareable(photo)]
    require(selected in ids, "Missing photo", 404)
    return dict(ref=item.ref(), photo_ids=ids, selected=selected, status=item.status)


@app.get("/api/public/inspection/photos/{pid}")
def public_photo(pid: str, req: Request, response: Response, image: Literal["original","annotated"] | None = None, db=DB):
    from telegram_results import annotated, preview_findings

    item, _ = quick_view.resolve(db, req.headers.get("x-report", ""))
    photo = db.query(Photo).filter_by(id=pid, inspection=item.id).first()
    require(photo and shareable(photo), "Missing photo", 404)
    headers = {"Cache-Control": "private, no-store"}
    if not image:
        response.headers.update(headers)
        return dict(failed=bool(photo.error) or item.status == "FAILED",
                    pending=not photo.result and not photo.error and item.status.startswith("AI_") and item.status != "AI_COMPLETED",
                    **preview_findings(photo, authorized=driver_advice.cleared(db, item)))
    if image == "annotated":
        require(photo.result, "No analysis", 404)
        content = annotated(photo, khmer=True, telegram_padding=False)
    else:
        with Image.open(storage / photo.id) as raw:
            buf = io.BytesIO()
            clean = ImageOps.exif_transpose(raw).convert("RGB")
            clean.info.clear()
            clean.save(buf, "JPEG", quality=92)
            content = buf.getvalue()
    return Response(content, media_type="image/jpeg", headers=headers)


@app.get("/api/inspections/{id}/photos/{pid}/preview")
def photo_preview(
    id: int, pid: str, response: Response, image: bool = False, user=ME, db=DB
):
    from telegram_results import annotated, preview_findings

    item = item_for(db, user, id)
    photo = db.get(Photo, pid)
    require(photo and photo.inspection == item.id, "Missing image", 404)
    headers = {"Cache-Control": "private, no-store"}
    if image:
        require(photo.result, "No analysis", 404)
        return Response(
            annotated(photo, khmer=True, telegram_padding=False),
            media_type="image/jpeg",
            headers=headers,
        )
    response.headers.update(headers)
    data = preview_findings(photo, authorized=driver_advice.cleared(db, item))
    if user.role in ADMINS and photo.source == "telegram":
        timing = db.get(TelegramTiming, pid)
        if timing and timing.run == item.run:
            data["delivery"] = timing.durations()
            data["delivery"]["pending"] = photo.telegram_driver_run != item.run and not item.notified
            from db import GroupDelivery
            group = db.get(GroupDelivery, pid)
            if group:
                data["delivery"]["group"] = dict(
                    forward_ms=group.forwarded_ms - timing.received_ms if group.forwarded_ms else None,
                    alert_ms=group.flagged_ms - timing.received_ms if group.flagged_ms else None,
                    error=group.error, pending=group.due is not None and bool(photo.result) and item.status in telegram_group.RESULT_STATUSES,
                )
    return dict(failed=bool(photo.error) or item.status == "FAILED", **data)


@app.get("/api/photos/{pid}")
def original(
    pid: str,
    req: Request,
    crop: int | None = None,
    db=DB,
    preview: bool = False,
    thumbnail: bool = False,
):
    p = db.get(Photo, pid)
    require(p, "Missing image", 404)
    if req.headers.get("x-report"):
        require(shared(db, req.headers["x-report"]).id == p.inspection and shareable(p))
    else:
        item_for(db, current(req, db), p.inspection)
    if preview or thumbnail:
        with Image.open(storage / p.id) as raw:
            size = 192 if thumbnail else 600
            raw.thumbnail((size, size))
            buf = io.BytesIO()
            ImageOps.exif_transpose(raw).convert("RGB").save(buf, "JPEG", quality=82)
            return Response(
                buf.getvalue(),
                media_type="image/jpeg",
                headers={"Cache-Control": "private, no-store"},
            )
    if crop is None and req.headers.get("x-report"):
        with Image.open(storage / p.id) as raw:
            buf = io.BytesIO()
            ImageOps.exif_transpose(raw).convert("RGB").save(buf, "JPEG", quality=92)
            return Response(
                buf.getvalue(),
                media_type="image/jpeg",
                headers={"Cache-Control": "private, no-store"},
            )
    if crop is None:
        return FileResponse(
            storage / p.id,
            media_type=p.mime,
            headers={"Cache-Control": "private, no-store"},
        )
    require(p.result and 0 <= crop < len(p.result["damages"]), "No finding", 404)
    box = p.result["damages"][crop]["bounding_box"]
    require(box, "No reliable location", 404)
    x, y, w, h = box
    with Image.open(storage / p.id) as raw:
        img = ImageOps.exif_transpose(raw)
        buf = io.BytesIO()
        img.crop(
            (
                int(x * p.width),
                int(y * p.height),
                max(int(x * p.width) + 1, round((x + w) * p.width)),
                max(int(y * p.height) + 1, round((y + h) * p.height)),
            )
        ).save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png")


@app.get("/api/inspections/{id}/export")
def export(id: int, format: Literal["csv", "xlsx"], user=ME, db=DB):
    from openpyxl import Workbook

    item = item_for(db, user, id)
    rows = [
        [
            "Inspection",
            "Status",
            "Image",
            "Component",
            "Damage",
            "Severity",
            "Description",
            "Recommendation",
            "Verified",
        ]
    ]
    for p in db.query(Photo).filter_by(inspection=id):
        for d in (p.result or {}).get("damages", []) or [{}]:
            rows.append(
                [item.ref(), item.status, p.id]
                + [
                    str(d.get(k, ""))
                    for k in [
                        "component_code",
                        "damage_type",
                        "severity",
                        "description",
                        "recommendation",
                        "verified",
                    ]
                ]
            )
    rows = [
        [("'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v) for v in row]
        for row in rows
    ]
    if format == "xlsx":
        book = Workbook()
        for row in rows:
            book.active.append(row)
        out = io.BytesIO()
        book.save(out)
        content = out.getvalue()
    else:
        out = io.StringIO()
        csv.writer(out).writerows(rows)
        content = out.getvalue().encode("utf-8-sig")
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="inspection-{id}.{format}"'
        },
    )


@app.put("/api/inspections/{id}/vehicle")
def identify(id: int, vehicle: int, user=ME, db=DB):
    item = item_for(db, user, id, True)
    require(
        user.role in EDITORS
        and item.status
        in (
            "AI_COMPLETED",
            "FAILED",
            "PARTIAL",
            "UNDER_REVIEW",
            "REINSPECTION_REQUIRED",
        )
    )
    target = db.get(Vehicle, vehicle)
    require(
        target
        and target.active
        and (user.role in ADMINS or target.department == user.department)
    )
    item.vehicle = vehicle
    item.department = target.department
    audit(db, user, "Vehicle confirmed", item, target.number)
    db.commit()
    return summary(db, item)


@app.get("/api/inspections/{id}/progress")
def progress(id: int, req: Request):
    from progress import stream
    from fastapi.responses import StreamingResponse

    with Session() as db:
        user = current(req, db)
        item_for(db, user, id)
        session_id = req.state.login.id
    return StreamingResponse(
        stream(id, session_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.put("/api/settings/upload-limit")
def save_upload_limit(data: UploadLimit, user=ADMIN, db=DB):
    row = db.query(Policy).filter_by(id=1).with_for_update().first()
    if row:
        row.settings = {**row.settings, **data.model_dump()}
    else:
        db.add(Policy(id=1, settings={**settings(db).model_dump(), **data.model_dump()}))
    audit(db, user, "Upload limit changed", note=data.model_dump_json())
    db.commit()
    return data


@app.put("/api/settings/video")
def save_video_limits(data: VideoLimits, user=ADMIN, db=DB):
    row = db.query(Policy).filter_by(id=1).with_for_update().first()
    if row:
        row.settings = {**row.settings, **data.model_dump()}
    else:
        db.add(Policy(id=1, settings={**settings(db).model_dump(), **data.model_dump()}))
    audit(db, user, "Video limits changed", note=data.model_dump_json())
    db.commit()
    return data


@app.get("/api/settings")
def read_settings(user=ADMIN, db=DB):
    return settings(db)


@app.put("/api/settings")
def write_settings(data: Settings, user=ADMIN, db=DB):
    saved = settings(db)
    for name in ("upload_limit", "video_frame_limit", "video_send_limit"):
        if name not in data.model_fields_set:
            setattr(data, name, getattr(saved, name))
    db.merge(Policy(id=1, settings=data.model_dump()))
    audit(db, user, "Analysis settings changed", note=data.model_dump_json())
    db.commit()
    return data


@app.get("/api/vehicles.xlsx")
def download_vehicles(user=ADMIN, db=DB):
    from fleet import workbook

    return Response(
        workbook(db),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=vehicles.xlsx"},
    )


@app.post("/api/vehicles/import")
def import_vehicles(file: UploadFile, user=ADMIN, db=DB):
    from fleet import import_book

    return {"count": import_book(db, file.file.read(4194305), user)}


@app.get("/api/vehicles/{id}/assignments")
def assignments(id: int, user=ADMIN, db=DB):
    return [
        dict(public(a), email=email)
        for a, email in db.query(Assignment, User.email)
        .join(User, Assignment.driver == User.id)
        .filter(Assignment.vehicle == id)
        .order_by(Assignment.id.desc())
    ]


@app.put("/api/vehicles/{id}/assignments")
def assign_driver(id: int, driver: int | None = None, user=ADMIN, db=DB):
    from fleet import assign

    return assign(db, id, driver, user)


app.add_api_websocket_route("/api/admin/live", monitor.stream)


@app.get("/api/admin/push")
def push_status(req: Request, user=ADMIN, db=DB):
    device = db.get(PushDevice, req.state.login.id)
    return dict(
        key=browser_push.public_key(db),
        enabled=bool(device),
        sound=bool(device and device.sound),
    )


@app.put("/api/admin/push")
def enable_push(req: Request, data: browser_push.Subscription, user=ADMIN, db=DB):
    return browser_push.register(db, req.state.login.id, data)


@app.delete("/api/admin/push")
def disable_push(req: Request, user=ADMIN, db=DB):
    db.query(PushDevice).filter_by(session_id=req.state.login.id).delete()
    db.commit()
    return {"enabled": False}


@app.get("/api/admin/monitor")
def admin_monitor(user=ADMIN, db=DB):
    return monitor.snapshot(db)


def visible_notices(db, user):
    active_ids = db.query(Inspection.id).filter(Inspection.deleted_at.is_(None))
    query = db.query(Notice).filter_by(owner=user.id)
    reminder = Notice.message.startswith(TRASH_NOTICE)
    active = Notice.inspection.in_(active_ids)
    if user.role not in ADMINS:
        return query.filter(active, ~reminder, ~Notice.message.startswith("Admin · "))
    setting = db.get(TrashSettings, 1)
    if setting and setting.enabled:
        return query.filter((active & ~reminder) | (~active & reminder))
    return query.filter(active, ~reminder)


@app.get("/api/notices")
def notices(user=ME, db=DB):
    query = visible_notices(db, user).filter_by(seen=False)
    return [public(n) for n in query.order_by(Notice.id.desc()).limit(30)]


@app.get("/api/notices/history")
def notice_history(
    before: int | None = Query(None, gt=0),
    group: Literal["all", "uploads", "updates"] = "all",
    q: str = Query("", max_length=180),
    unread: bool = False,
    user=ME,
    db=DB,
):
    base = visible_notices(db, user)
    inbox = base.filter_by(seen=False)
    query = inbox if unread else base
    if before is not None:
        query = query.filter(Notice.id < before)
    submission = Notice.message.startswith("Admin · ")
    if group != "all":
        query = query.filter(submission if group == "uploads" else ~submission)
    if q.strip():
        query = query.filter(Notice.message.icontains(q.strip(), autoescape=True))
    rows = query.order_by(Notice.id.desc()).limit(31).all()
    return dict(
        items=[public(n) for n in rows[:30]],
        before=rows[29].id if len(rows) > 30 else None,
        unread=inbox.count(),
    )


@app.post("/api/notices/read-all")
def read_all_notices(through: int = Query(..., gt=0), user=ME, db=DB):
    # Leave notifications received after the displayed inbox snapshot unread.
    count = (
        visible_notices(db, user)
        .filter(Notice.id <= through, Notice.seen.is_(False))
        .update({"seen": True}, synchronize_session=False)
    )
    db.commit()
    return {"marked": count}


@app.post("/api/notices/{id}/read")
def dismiss(id: int, user=ME, db=DB):
    visible_notices(db, user).filter_by(id=id).update(
        {"seen": True}, synchronize_session=False
    )
    db.commit()
    return {"ok": True}


@app.post("/api/inspections/{id}/repair-images")
def repair_image(id: int, file: UploadFile, user=ME, db=DB):
    require(user.role in (*REVIEWERS, "technician"))
    item = item_for(db, user, id, True)
    require(
        item.status in ("REPAIR_REQUIRED", "REPAIR_IN_PROGRESS"), "No open repair", 409
    )
    repair = db.query(Repair).filter_by(inspection=id).one()
    require(
        db.query(RepairImage).filter_by(repair=repair.id).count() < 20,
        "Maximum 20 evidence photos",
        409,
    )
    data = file.file.read(12582913)
    mime, *_ = validate(data)
    image = RepairImage(
        repair=repair.id,
        mime=mime,
        owner=user.id,
        stage="before" if item.status == "REPAIR_REQUIRED" else "after",
    )
    db.add(image)
    db.flush()
    path = storage / image.id
    try:
        path.write_bytes(data)
        audit(db, user, "Repair evidence uploaded", item, image.stage)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return public(image)


@app.get("/api/repair-images/{key}")
def read_repair_image(key: str, user=ME, db=DB):
    image = db.get(RepairImage, key)
    require(image, "Unknown image", 404)
    item_for(db, user, db.get(Repair, image.repair).inspection)
    return FileResponse(
        storage / image.id,
        media_type=image.mime,
        headers={"Cache-Control": "private, no-store"},
    )


def send_export(key):
    from jobs import export_pdf

    export_pdf.apply_async(args=[key], retry=False)


@app.post("/api/inspections/{id}/pdf")
def create_pdf(id: int, user=ME, db=DB):
    item = item_for(db, user, id, True)
    require(
        item.status not in ("AI_QUEUED", "AI_PROCESSING", "AI_PRELIMINARY_COMPLETED"),
        "Wait for analysis",
        409,
    )
    existing = (
        db.query(Export)
        .filter_by(owner=user.id, inspection=id)
        .filter(Export.status.in_(["queued", "processing"]))
        .first()
    )
    if existing:
        return public(existing)
    require(
        db.query(Export)
        .filter(Export.owner == user.id, Export.created > now() - 60)
        .count()
        < 10,
        "Too many exports",
        429,
    )
    job = Export(owner=user.id, inspection=id)
    db.add(job)
    audit(db, user, "PDF requested", item)
    db.commit()
    try:
        send_export(job.id)
    except Exception:
        import logging

        logging.warning("PDF dispatch deferred to scheduler")
    return public(job)


@app.get("/api/exports/{key}")
def export_status(key: str, download: bool = False, user=ME, db=DB):
    job = db.get(Export, key)
    require(
        job and job.owner == user.id and job.created > now() - 86400,
        "Export expired or missing",
        404,
    )
    item = item_for(db, user, job.inspection)
    if not download:
        return public(job)
    require(job.status == "ready", "PDF unavailable", 409)
    return FileResponse(
        storage / (key + ".pdf"),
        media_type="application/pdf",
        filename=f"inspection-{item.id}.pdf",
    )


@app.get("/api/sessions")
def sessions(req: Request, user=ME, db=DB):
    return [
        {
            "current": s.id == req.state.login.id,
            "expires": s.expires,
            "key": digest(s.id),
        }
        for s in db.query(Login).filter(Login.user == user.id, Login.valid())
    ]


@app.delete("/api/sessions/{key}")
def revoke_session(key: str, req: Request, user=ME, db=DB):
    row = next(
        (s for s in db.query(Login).filter_by(user=user.id) if digest(s.id) == key),
        None,
    )
    require(row and row.id != req.state.login.id, "Select a different session", 422)
    db.delete(row)
    audit(db, user, "Revoked session")
    db.commit()
    return {"ok": True}


class PasswordChange(BaseModel):
    old: str = Field(max_length=256)
    password: str = Field(min_length=12, max_length=256)


@app.put("/api/password")
def change_password(data: PasswordChange, user=ME, db=DB):
    try:
        passwords.verify(user.password, data.old)
    except VerificationError:
        raise HTTPException(403, "Current password is incorrect")
    user.password = passwords.hash(data.password)
    db.query(Login).filter_by(user=user.id).delete()
    db.query(Reset).filter_by(owner=user.id).delete()
    audit(db, user, "Password changed")
    db.commit()
    return {"ok": True}


@app.get("/api/corrections.jsonl")
def corrections(user=ADMIN, db=DB):
    from fastapi.responses import StreamingResponse

    def rows():
        with Session() as read:
            for rev, p in (
                read.query(Revision, Photo)
                .join(Photo, Photo.id == Revision.photo)
                .join(Inspection, Inspection.id == Photo.inspection)
                .order_by(Revision.id)
                .yield_per(50)
            ):
                yield json.dumps(
                    dict(
                        photo=rev.photo,
                        sha256=p.sha,
                        inspection=p.inspection,
                        created=rev.created,
                        before=rev.before,
                        after=rev.after,
                    ),
                    ensure_ascii=False,
                ) + "\n"

    audit(db, user, "Exported human corrections")
    db.commit()
    return StreamingResponse(
        rows(),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="corrections.jsonl"'},
    )


@app.get("/api/performance")
def performance(user=ADMIN, db=DB):
    import math
    from collections import Counter

    attempts = db.query(Attempt).order_by(Attempt.id.desc()).limit(10000).all()
    requests = [
        r for r in attempts if r.outcome not in ("cached", "RateLimit", "DailyBudget")
    ]
    times = sorted(r.duration_ms for r in requests if r.outcome == "ok")
    costs = [r.estimated_micros for r in requests if r.estimated_micros is not None]

    def percentile(q):
        return times[math.ceil(len(times) * q) - 1] if times else None

    def token_count(k):
        values = [getattr(r, k) for r in requests if getattr(r, k) is not None]
        return sum(values) if values else None

    states = dict(
        db.query(Inspection.status, func.count()).group_by(Inspection.status).all()
    )
    return dict(
        attempts=len(attempts),
        requests=len(requests),
        success=len(times),
        failed=len(requests) - len(times),
        p50=percentile(0.50),
        p95=percentile(0.95),
        cache_hits=sum(r.outcome == "cached" for r in attempts),
        limited=sum(
            r.outcome in ("HTTP 429", "RateLimit", "DailyBudget") for r in attempts
        ),
        estimated_usd=sum(costs) / 1e6 if costs else None,
        priced=len(costs),
        input_tokens=token_count("input_tokens"),
        output_tokens=token_count("output_tokens"),
        modes=Counter(r.mode or "Unrecorded" for r in requests),
        queued=states.get("AI_QUEUED", 0),
        processing=states.get("AI_PROCESSING", 0)
        + states.get("AI_PRELIMINARY_COMPLETED", 0),
        failed_jobs=states.get("FAILED", 0),
    )


class BotSettings(BaseModel):
    token: str = ""
    enabled: bool = False


@app.post("/api/telegram/group/test")
def test_group(data: telegram_group.Destination, user=ADMIN, db=DB):
    return dict(title=telegram_group.verify(db, int(data.chat))["title"])


@app.post("/api/telegram/group")
def save_group(data: telegram_group.Settings, user=ADMIN, db=DB):
    return telegram_group.save(db, data, user)


@app.post("/api/telegram/actions")
def save_actions(data: telegram_actions.Buttons, user=ADMIN, db=DB):
    from db import TelegramActionSettings

    buttons = data.model_dump()
    db.merge(TelegramActionSettings(id=1, buttons=buttons))
    audit(db, user, "Telegram actions saved", note=json.dumps(buttons))
    db.commit()
    return buttons


@app.get("/api/telegram")
def telegram_status(
    user=ADMIN,
    db=DB,
    search: str = Query("", max_length=100),
    page: int = Query(1, ge=1, le=1000000),
):
    try:
        enabled, token, username, revision = configuration(db)
    except InvalidToken:
        enabled, token, username, revision = False, "", None, "token-unreadable"
    webhook = env.get("TELEGRAM_MODE") == "webhook"
    state = "disabled"
    if webhook:
        state = "webhook"
    elif enabled:
        status = cache.get("sv:telegram:poll:" + revision)
        state = status.decode() if status else "waiting"
    accounts = db.query(User).filter(User.telegram.isnot(None))
    term = search.strip().lstrip("@")
    if term:
        accounts = accounts.filter(
            User.telegram.contains(term, autoescape=True)
            | User.telegram_name.icontains(term, autoescape=True)
            | User.telegram_username.icontains(term, autoescape=True)
        )
    count = accounts.count()
    people = (
        accounts.order_by(User.telegram_last_seen.desc(), User.id.desc())
        .offset((page - 1) * 10)
        .limit(10)
        .all()
    )
    totals = dict(
        db.query(Inspection.owner, func.count(Inspection.id))
        .filter(
            Inspection.source == "telegram",
            Inspection.owner.in_([u.id for u in people]),
        )
        .group_by(Inspection.owner)
        .all()
    )
    uploads = (
        db.query(Inspection, User)
        .join(User, User.id == Inspection.owner)
        .filter(Inspection.source == "telegram")
        .order_by(Inspection.id.desc())
        .limit(20)
        .all()
    )
    photos = dict(
        db.query(Photo.inspection, func.count(Photo.id))
        .filter(
            Photo.inspection.in_([i.id for i, _ in uploads]), Photo.source == "telegram"
        )
        .group_by(Photo.inspection)
        .all()
    )
    return dict(
        enabled=enabled,
        upload_limit=settings(db).upload_limit,
        video_frame_limit=settings(db).video_frame_limit,
        video_send_limit=settings(db).video_send_limit,
        group=telegram_group.settings(db, token),
        actions=telegram_actions.settings(db),
        action_totals=telegram_actions.totals(db),
        configured=bool(token),
        username=username,
        state=state,
        ready=db.query(Provider).filter_by(enabled=True).first() is not None,
        count=count,
        accounts=[
            dict(
                telegram=u.telegram,
                name=u.telegram_name,
                username=u.telegram_username,
                first_seen=u.telegram_first_seen,
                last_seen=u.telegram_last_seen,
                inspections=totals.get(u.id, 0),
            )
            for u in people
        ],
        uploads=[
            dict(
                id=i.id,
                ref=i.ref(),
                telegram=u.telegram,
                username=u.telegram_username,
                name=u.telegram_name,
                created=i.created,
                status=i.status,
                photos=photos.get(i.id, 0),
            )
            for i, u in uploads
        ],
    )


@app.get("/api/telegram/accounts/{telegram}/photos")
def telegram_photos(telegram: str, page: int = Query(1, ge=1), user=ADMIN, db=DB):
    account = db.query(User).filter_by(telegram=telegram).first()
    require(account, "Telegram account not found", 404)
    rows = (
        db.query(Photo, Inspection)
        .join(Inspection, Inspection.id == Photo.inspection)
        .filter(
            Inspection.owner == account.id,
            Inspection.source == "telegram",
            Photo.source == "telegram",
        )
    )
    total = rows.count()
    items = (
        rows.order_by(Inspection.id.desc(), Photo.id).offset((page - 1) * 12).limit(12)
    )
    return dict(
        total=total,
        page=page,
        account=dict(
            telegram=account.telegram,
            name=account.telegram_name,
            username=account.telegram_username,
        ),
        photos=[
            dict(
                public(
                    photo,
                    "sha",
                    "telegram_message_id",
                    "telegram_language",
                    "telegram_sent_run", "telegram_driver_run",
                ),
                ref=item.ref(),
                created=item.created,
                mode=item.mode,
                purpose=item.purpose,
                status=item.status,
                error=photo.error or (item.error if not photo.result else None),
            )
            for photo, item in items
        ],
    )


@app.post("/api/telegram/test")
def telegram_test(data: BotSettings, user=ADMIN, db=DB):
    require(
        env.get("TELEGRAM_MODE") != "webhook", "Webhook mode is managed in .env", 409
    )
    return {"username": verify_bot(data.token.strip() or configuration(db)[1])}


@app.post("/api/telegram")
def telegram_save(data: BotSettings, user=ADMIN, db=DB):
    require(
        env.get("TELEGRAM_MODE") != "webhook", "Webhook mode is managed in .env", 409
    )
    supplied = data.token.strip()
    if supplied:
        token = supplied
        username = verify_bot(token)
    else:
        _, token, username, _ = configuration(db)
        require(token, "Enter a token first.", 422)
        if data.enabled:
            username = verify_bot(token)
    db.merge(
        TelegramConfig(
            id=1,
            enabled=data.enabled,
            secret=cipher().encrypt(token.encode()).decode(),
            username=username,
            revision=uid(),
        )
    )
    audit(
        db,
        user,
        "Telegram settings saved",
        note="Enabled" if data.enabled else "Disabled",
    )
    db.commit()
    return {"ok": True}


@app.post("/api/v1/telegram/webhook")
async def telegram_webhook(req: Request):
    from redis.asyncio import Redis as AsyncRedis

    expected = env.get("TELEGRAM_WEBHOOK_SECRET", "")
    supplied = req.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    require(
        env.get("TELEGRAM_ENABLED") == "true"
        and env.get("TELEGRAM_MODE") == "webhook"
        and len(expected) >= 32
        and secrets.compare_digest(expected.encode(), supplied.encode())
    )
    raw = await req.body()
    require(len(raw) <= 1048576, "Update too large", 413)
    from aiogram import Bot
    from aiogram.types import Update
    from bot import dp

    try:
        update = Update.model_validate_json(raw)
    except ValueError:
        raise HTTPException(422, "Invalid Telegram update")
    key = f"sv:telegram:update:{update.update_id}"
    async with AsyncRedis.from_url(env["REDIS_URL"]) as redis:
        if not await redis.set(key, "pending", ex=120, nx=True):
            require(await redis.get(key) == b"done", "Update in progress", 503)
            return {"ok": True}
        try:
            from telegram_config import bot_session

            async with Bot(token=env["TELEGRAM_BOT_TOKEN"], session=bot_session()) as bot:
                await dp.feed_update(bot, update)
            await redis.set(key, "done", ex=86400)
        except Exception:
            await redis.delete(key)
            raise HTTPException(503, "Telegram delivery unavailable") from None
    return {"ok": True}


@app.get("/api/analytics")
def analytics(
    start: date | None = None,
    end: date | None = None,
    kind: Literal["TRUCK", "TRAILER", "CONTAINER"] | None = None,
    department: str | None = None,
    format: Literal["csv", "xlsx", "json"] = "json",
    user=ME,
    db=DB,
):
    from analytics import aggregate, export_report

    require(not start or not end or start <= end, "Invalid period", 422)
    rows, stats = aggregate(db, user, start, end, kind, department)
    if format != "json":
        return export_report(rows, stats, format)
    return {
        "count": len(rows),
        "observations": sum(r["observations"] for r in rows),
        "verified": sum(r["verified"] for r in rows),
        "stats": stats,
    }


@app.post("/api/users/{id}/reset")
def reset_link(id: int, user=ADMIN, db=DB):
    owner = db.query(User).filter_by(id=id, active=True).with_for_update().first()
    require(
        owner
        and owner.role != "telegram"
        and owner.id != user.id
        and (user.role == "admin" or owner.role not in ADMINS)
    )
    token = secrets.token_urlsafe(32)
    db.query(Reset).filter_by(owner=id).delete()
    db.add(Reset(id=digest(token), owner=id, expires=now() + 900))
    audit(db, user, "Issued password reset", note=owner.email)
    db.commit()
    return {
        "url": env.get("APP_BASE_URL", "http://localhost:8087").rstrip("/")
        + "/#reset="
        + token
    }


class Recovery(BaseModel):
    token: str = Field(min_length=40, max_length=64)
    password: str = Field(min_length=12, max_length=256)


@app.post("/api/reset")
def reset_password(data: Recovery, db=DB):
    token = db.query(Reset).filter_by(id=digest(data.token)).with_for_update().first()
    require(token and token.expires > now(), "Expired or invalid reset link", 404)
    user = db.get(User, token.owner)
    require(user.active and user.role != "telegram")
    user.password = passwords.hash(data.password)
    db.query(Login).filter_by(user=user.id).delete()
    db.query(Reset).filter_by(owner=user.id).delete()
    audit(db, user, "Password reset")
    db.commit()
    return {"ok": True}


@app.get("/api/v1/components")
def component_list(user=ME):
    return catalog


@app.get("/api/v1/roles")
def role_list(user=ADMIN):
    return ROLES


@app.get("/api/v1/inspections/{id}/history")
def history(id: int, user=ME, db=DB):
    item = item_for(db, user, id)
    return [
        public(e)
        for e in db.query(Event).filter_by(inspection=item.id).order_by(Event.id)
    ]


@app.get("/api/v1/inspections/{id}/images")
def images(id: int, user=ME, db=DB):
    item = item_for(db, user, id)
    return [
        public(
            p, "sha", "telegram_message_id", "telegram_language", "telegram_sent_run", "telegram_driver_run"
        )
        for p in db.query(Photo).filter_by(inspection=item.id)
    ]


@app.get("/api/v1/ai/jobs")
def jobs(page: int = Query(1, ge=1), user=ADMIN, db=DB):
    return [
        summary(db, item)
        for item in scope(db, user)
        .filter(
            Inspection.status.in_(
                [
                    "AI_QUEUED",
                    "AI_PROCESSING",
                    "AI_PRELIMINARY_COMPLETED",
                    "PARTIAL",
                    "FAILED",
                ]
            )
        )
        .order_by(Inspection.id.desc())
        .offset((page - 1) * 50)
        .limit(50)
    ]


def mount_versioned_routes():
    from fastapi.routing import APIRoute

    for route in list(app.routes):
        if (
            not isinstance(route, APIRoute)
            or not route.path.startswith("/api/")
            or route.path.startswith("/api/v1/")
        ):
            continue
        tail = route.path[5:]
        if tail in (
            "login",
            "logout",
            "me",
            "password",
            "reset",
            "sessions",
        ) or tail.startswith("sessions/"):
            tail = "auth/" + tail
        if tail.startswith("providers") or tail in ("performance", "metrics"):
            tail = "ai/" + tail
        if tail == "audit":
            tail = "audit-logs"
        app.add_api_route(
            "/api/v1/" + tail,
            route.endpoint,
            methods=sorted(route.methods),
            tags=["v1"],
        )
        route.include_in_schema = False
    app.add_api_route(
        "/api/v1/inspections/{id}/report", detail, methods=["GET"], tags=["v1"]
    )
    app.add_api_route("/api/v1/ready", health, methods=["GET"], tags=["v1"])


mount_versioned_routes()
