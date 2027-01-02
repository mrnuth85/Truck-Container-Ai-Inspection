from driver_advice import cleared
from comparison import valid_container
import json
from db import Submission, TelegramConfirmation, TelegramTiming, container_parts
from db import RepairImage, Notice, User
import hmac
from routing import settings
import hashlib
import io
import secrets
from PIL import Image, ImageOps, UnidentifiedImageError
from fastapi import HTTPException
from db import (
    Inspection,
    Photo,
    Share,
    Vehicle,
    Event,
    Repair,
    storage,
    now,
    uid,
    digest,
    env,
    public,
    audit,
    catalog,
)

MODES = ("FAST", "STANDARD", "ADVANCED")
ROLES = (
    "admin",
    "administrator",
    "supervisor",
    "inspector",
    "driver",
    "technician",
    "viewer",
)
ADMINS = ROLES[:2]
REVIEWERS = ROLES[:3]
EDITORS = ROLES[:5]
TRANSITIONS = {
    "DRAFT": ["SUBMITTED"],
    "SUBMITTED": ["AI_QUEUED"],
    "AI_QUEUED": ["AI_PROCESSING", "CANCELLED"],
    "AI_PROCESSING": ["AI_PRELIMINARY_COMPLETED", "FAILED", "CANCELLED"],
    "AI_PRELIMINARY_COMPLETED": ["AI_COMPLETED", "PARTIAL", "FAILED", "CANCELLED"],
    "AI_COMPLETED": ["PENDING_REVIEW", "SUBMITTED"],
    "FAILED": ["SUBMITTED"],
    "PARTIAL": ["SUBMITTED", "PENDING_REVIEW"],
    "CANCELLED": ["SUBMITTED"],
    "PENDING_REVIEW": ["UNDER_REVIEW"],
    "UNDER_REVIEW": ["APPROVED", "REJECTED", "REINSPECTION_REQUIRED"],
    "REINSPECTION_REQUIRED": ["SUBMITTED"],
    "REJECTED": ["SUBMITTED"],
    "APPROVED": ["REPAIR_REQUIRED", "CLOSED"],
    "REPAIR_REQUIRED": ["REPAIR_IN_PROGRESS"],
    "REPAIR_IN_PROGRESS": ["REPAIR_VERIFIED"],
    "REPAIR_VERIFIED": ["CLOSED"],
}


def require(ok, reason="Access denied", code=403):
    if not ok:
        raise HTTPException(code, reason)


def scope(db, user):
    q = db.query(Inspection)
    if user.role in ("driver", "inspector", "telegram"):
        return q.filter_by(owner=user.id)
    if user.role not in ADMINS:
        return q.filter_by(department=user.department)
    return q


def move(db, item, status, user=None, note=""):
    require(status in TRANSITIONS.get(item.status, []), "Invalid status change", 409)
    item.status = status
    item.changed = now()
    audit(db, user, status, item, note)
    recipients = {item.owner}
    if status in ("PENDING_REVIEW", "REPAIR_REQUIRED", "REPAIR_IN_PROGRESS"):
        role = "technician" if status == "REPAIR_REQUIRED" else "supervisor"
        recipients.update(
            u.id
            for u in db.query(User).filter_by(
                department=item.department, active=True, role=role
            )
        )
    if status not in (
        "SUBMITTED",
        "AI_QUEUED",
        "AI_PROCESSING",
        "AI_PRELIMINARY_COMPLETED",
    ):
        for recipient in recipients:
            if not user or recipient != user.id:
                db.add(
                    Notice(
                        owner=recipient,
                        inspection=item.id,
                        message=item.ref() + " · " + status,
                    )
                )


def queue(db, item, user):
    from telegram_screening import WARNINGS
    from db import VisionWait
    db.query(VisionWait).filter(VisionWait.photo.in_(db.query(Photo.id).filter_by(inspection=item.id))).delete(synchronize_session=False)
    item.bypass_cache = item.status != "DRAFT"
    move(db, item, "SUBMITTED", user)
    item.run = uid()
    item.error = None
    item.notified = False
    for p in db.query(Photo).filter_by(inspection=item.id):
        if p.error in WARNINGS:
            continue
        p.result = p.error = p.provider = p.model = p.duration_ms = None
    move(db, item, "AI_QUEUED", user)


def dispatch(item):
    try:
        from jobs import analyze

        analyze.apply_async(args=[item.id, item.run], retry=False)
    except Exception:
        # The scheduler recovers committed queue entries when Redis returns.
        import logging

        logging.warning("Dispatch deferred for inspection %d", item.id)
        return
    if item.source == "telegram" and item.mode == "FAST":
        # Optional and independent of analysis or delivery. No photo, token or
        # chat identifier goes into the preconnection task.
        try:
            from jobs import prepare_reply

            prepare_reply.apply_async(expires=3, retry=False)
        except Exception:
            pass


def validate(data):
    require(0 < len(data) <= 12 * 1024**2, "Maximum 12 MB per photo", 413)
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as im:
            require(
                128 <= min(im.size)
                and im.width * im.height <= 32000000
                and not getattr(im, "is_animated", False),
                "Use a still image between 128px and 32 MP",
                422,
            )
            im.load()
            return Image.MIME[im.format], *ImageOps.exif_transpose(im).size
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Invalid JPEG, PNG or WebP")


def submit(
    db,
    user,
    images,
    mode,
    purpose,
    vehicle=None,
    source="web",
    item=None,
    request_key=None,
    telegram_messages=None,
    telegram_bot_id=None,
    confirmation=None,
    telegram_language="km",
    telegram_arrivals=None,
    bypass_cache=False,
    video=False,
):
    if source == "telegram":
        require(user.active and user.telegram and item is None)
        require(not vehicle or user.role in EDITORS)
    else:
        require(user.role in EDITORS)
    # Video frames have their own limit, separate from the photo upload limit.
    limit = settings(db).video_frame_limit if video else settings(db).upload_limit
    require(
        mode in MODES and 1 <= len(images) <= limit and len(purpose) <= 180,
        "Invalid mode, purpose or image count",
        422,
    )
    if request_key:
        require(len(request_key) <= 160, "Invalid request key", 422)
        key = digest(f"{source}:{user.id}:{request_key}")
        fingerprint = digest(
            json.dumps(
                [
                    mode,
                    purpose,
                    vehicle,
                    item.id if item else None,
                    [hashlib.sha256(data).hexdigest() for data in images],
                ]
            )
        )
        db.query(User).filter_by(id=user.id).with_for_update().one()
        existing = db.query(Submission).filter_by(id=key).with_for_update().first()
        if existing:
            require(
                existing.fingerprint == fingerprint,
                "Request key already used with different content",
                409,
            )
            prior = scope(db, user).filter_by(id=existing.inspection).first()
            require(prior, "Inspection unavailable", 404)
            return prior
    if vehicle:
        v = db.get(Vehicle, vehicle)
        require(
            v and v.active and (user.role in ADMINS or v.department == user.department)
        )
    is_new = item is None
    if not item:
        item = Inspection(
            owner=user.id,
            source=source,
            vehicle=vehicle,
            department=v.department if vehicle else user.department,
        )
        db.add(item)
        db.flush()
        audit(db, user, "DRAFT", item)
        if source == "telegram" and confirmation:
            bot_id, message_id = confirmation
            db.add(
                TelegramConfirmation(
                    inspection=item.id,
                    bot_id=bot_id,
                    chat_id=int(user.telegram),
                    message_id=message_id,
                )
            )
    if request_key:
        db.add(Submission(id=key, fingerprint=fingerprint, inspection=item.id))
    item.mode, item.purpose = mode, purpose
    photos = db.query(Photo).filter_by(inspection=item.id).all()
    seen = {p.sha for p in photos}
    paths = []
    arrivals = {}
    forwards = []
    if source == "telegram" and telegram_bot_id:
        from db import GroupDelivery, TelegramGroup

        group = db.get(TelegramGroup, 1)
        if not group or not group.enabled or group.bot != telegram_bot_id:
            group = None
    else:
        group = None
    try:
        storage.mkdir(exist_ok=True, parents=True)
        for index, data in enumerate(images):
            sha = hashlib.sha256(data).hexdigest()
            if sha in seen:
                continue
            seen.add(sha)
            require(len(seen) <= limit, f"Up to {limit} unique photos per inspection", 422)
            mime, w, h = validate(data)
            photo = Photo(
                id=uid(),
                inspection=item.id,
                source=source,
                sha=sha,
                mime=mime,
                width=w,
                height=h,
            )
            if source == "telegram":
                photo.telegram_language = telegram_language
                if telegram_arrivals is not None:
                    arrivals[photo.id] = telegram_arrivals[index]
                if telegram_messages:
                    photo.telegram_message_id = telegram_messages[index]
                    if group:
                        forwards.append(photo.id)
            path = storage / photo.id
            with path.open("xb") as f:
                paths.append(path)
                f.write(data)
            db.add(photo)
        require(paths, "Duplicate evidence", 409)
        queue(db, item, user)
        if bypass_cache:
            item.bypass_cache = True
        for pid in forwards:
            db.add(GroupDelivery(photo=pid, revision=group.revision, sender=int(user.telegram)))
        for photo_id, received in arrivals.items():
            db.add(TelegramTiming(photo=photo_id, run=item.run, received_ms=received))
        sender = user.email
        if source == "telegram":
            sender = user.telegram_name or (
                f"@{user.telegram_username}"
                if user.telegram_username
                else f"ID {user.telegram}"
            )
        action = "New inspection" if is_new else "Photos added"
        message = f"Admin · {action} · {item.ref()} · {source.title()} · {sender}"
        for (admin_id,) in db.query(User.id).filter(
            User.active.is_(True), User.role.in_(ADMINS)
        ):
            db.add(Notice(owner=admin_id, inspection=item.id, message=message[:180]))
        from browser_push import enqueue, dispatch_push

        push_pending = is_new and enqueue(db, item)
        db.commit()
    except Exception:
        db.rollback()
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    dispatch(item)
    if push_pending:
        dispatch_push(item.id)
    return item


def signature(value):
    return hmac.digest(
        env["REPORT_SIGNING_SECRET"].encode(), value.encode(), "sha256"
    ).hex()


def share(db, item):
    nonce = secrets.token_urlsafe(32)
    token = nonce + "." + signature(nonce)
    db.add(
        Share(
            id=digest(token),
            inspection=item.id,
            expires=now() + 60 * settings(db).share_minutes,
        )
    )
    base = env.get("TELEGRAM_PUBLIC_BASE_URL") or env.get(
        "APP_BASE_URL", "http://localhost:8087"
    )
    return base.rstrip("/") + "/#share=" + token


def summary(db, item):
    vehicle = db.get(Vehicle, item.vehicle) if item.vehicle else None
    return dict(
        public(item, "run", "notified", "bypass_cache"),
        ref=item.ref(),
        number=vehicle.number if vehicle else None,
    )


def report(db, item, shared=False):
    data = summary(db, item)
    data["driver_cleared"] = cleared(db, item)
    photos = db.query(Photo).filter_by(inspection=item.id).all()
    if shared:
        from telegram_screening import shareable
        photos = [p for p in photos if shareable(p)]
    data["photos"] = [
        public(
            p,
            "sha",
            "telegram_message_id",
            "telegram_language",
            "telegram_sent_run",
            "telegram_driver_run",
        )
        for p in photos
    ]
    results = [p.result for p in photos if p.result]
    for r in results:
        number = r.get("vehicle_identification", {}).get("container_number")
        if number and not valid_container(number):
            r.setdefault("quality_issues", []).append(
                "Container identifier failed its ISO 6346 check. Confirm from the original."
            )
    kinds = {r["vehicle_type"] for r in results} - {"UNKNOWN"}
    kind = (
        db.get(Vehicle, item.vehicle).kind
        if item.vehicle
        else next(iter(kinds))
        if len(kinds) == 1
        else "UNKNOWN"
    )
    if kind == "CONTAINER":
        data["part_names_km"] = {
            code: part["km"] for code, part in container_parts.items()
        }
    checks = {key: "NOT_VISIBLE" for key in catalog.get(kind, {})}
    # Keep old reports on the checklist available when those photos were analyzed.
    if (
        kind == "CONTAINER"
        and results
        and all(r.get("catalog_version", 1) == 1 for r in results)
    ):
        checks = {k: v for k, v in checks.items() if container_parts[k]["id"] <= 27}
    for r in results:
        for c in r["components"]:
            key = c["code"]
            if (
                key in checks
                and checks[key] != "DAMAGE_DETECTED"
                and c["status"] != "NOT_VISIBLE"
            ):
                checks[key] = c["status"]
        for d in r["damages"]:
            if d["component_code"] in checks:
                checks[d["component_code"]] = "DAMAGE_DETECTED"
    observations = [d for r in results for d in r["damages"]]
    severity = ["UNKNOWN", "MINOR", "MODERATE", "MAJOR", "CRITICAL"]
    data.update(
        overall=max(
            [d["severity"] for d in observations],
            key=severity.index,
            default="UNKNOWN" if not results else "NO_REPORTED_DAMAGE",
        ),
        kind=kind,
        checklist=checks,
        coverage=(
            round(
                100
                * sum(c in ("DAMAGE_DETECTED", "VISIBLE") for c in checks.values())
                / len(checks)
            )
            if checks
            else None
        ),
    )
    if shared:
        for key in ("department", "owner", "vehicle"):
            data.pop(key, None)
    else:
        data["events"] = [
            public(e)
            for e in db.query(Event).filter_by(inspection=item.id).order_by(Event.id)
        ]
        repair = db.query(Repair).filter_by(inspection=item.id).first()
        data["repair"] = public(repair) if repair else None
        if repair:
            data["repair"]["reference"] = (
                item.ref().split("/")[1][:2] + f"-{repair.id:06}"
            )
            data["repair"]["images"] = [
                public(im) for im in db.query(RepairImage).filter_by(repair=repair.id)
            ]
    return data
