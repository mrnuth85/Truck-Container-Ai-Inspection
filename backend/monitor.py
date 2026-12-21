"""Admin monitoring reads committed inspections from all submission processes."""

import asyncio
from datetime import datetime, timedelta, timezone

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from db import Event, Inspection, Login, Notice, Photo, Session, User, digest, now
from workflow import ADMINS

LOCAL = timezone(timedelta(hours=7))
ACTIVE = ("SUBMITTED", "AI_QUEUED", "AI_PROCESSING", "AI_PRELIMINARY_COMPLETED")


def snapshot(db):
    stamp = now()
    midnight = int(
        datetime.fromtimestamp(stamp, LOCAL)
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .timestamp()
    )
    today = db.query(Inspection).filter(Inspection.created >= midnight)
    total, people = today.with_entities(
        func.count(Inspection.id), func.count(func.distinct(Inspection.owner))
    ).one()
    bucket = func.floor((Inspection.created - midnight) / 3600)
    hourly = [0] * 24
    for hour, count in today.with_entities(bucket, func.count()).group_by(bucket):
        if 0 <= hour < 24:
            hourly[int(hour)] = count
    rows = []
    for item, user in (
        db.query(Inspection, User)
        .join(User, Inspection.owner == User.id)
        .order_by(Inspection.id.desc())
        .limit(50)
    ):
        telegram = item.source == "telegram"
        rows.append(
            dict(
                id=item.id,
                ref=item.ref(),
                source=item.source,
                mode=item.mode,
                status=item.status,
                created=item.created,
                purpose=item.purpose,
                submitter=(
                    (
                        user.telegram_name
                        or (
                            f"@{user.telegram_username}"
                            if user.telegram_username
                            else f"ID {user.telegram}"
                        )
                    )
                    if telegram
                    else user.email
                ),
                telegram_submitter=(
                    dict(
                        name=user.telegram_name,
                        username=user.telegram_username,
                        telegram=user.telegram,
                    )
                    if telegram
                    else None
                ),
                photo_ids=[],
            )
        )
    photos = {r["id"]: r["photo_ids"] for r in rows}
    if photos:
        for inspection, pid in (
            db.query(Photo.inspection, Photo.id)
            .filter(Photo.inspection.in_(photos.keys()))
            .order_by(Photo.inspection, Photo.telegram_message_id, Photo.id)
        ):
            photos[inspection].append(pid)
    return dict(
        as_of=stamp,
        today=total,
        submitters=people,
        hourly=hourly,
        telegram=today.filter_by(source="telegram").count(),
        failed=today.filter_by(status="FAILED").count(),
        active=db.query(Inspection).filter(Inspection.status.in_(ACTIVE)).count(),
        items=rows,
    )


def revision(token):
    # One short query per tick. No session or pooled connection held while waiting.
    with Session() as db:
        row = db.execute(
            select(
                User.id,
                select(func.max(Event.id)).scalar_subquery(),
                select(func.max(Notice.id))
                .where(Notice.owner == User.id, Notice.seen.is_(False))
                .correlate(User)
                .scalar_subquery(),
            )
            .select_from(Login)
            .join(User, User.id == Login.user)
            .where(
                Login.id == token,
                Login.expires > now(),
                User.active.is_(True),
                User.role.in_(ADMINS),
            )
        ).first()
        return list(row) if row else None


async def stream(socket: WebSocket):
    scheme = "https" if socket.url.scheme == "wss" else "http"
    if socket.headers.get("origin") != f"{scheme}://{socket.headers.get('host')}":
        await socket.close(code=1008)
        return
    token = digest(socket.cookies.get("sv", ""))
    previous = None
    ticks = 0
    try:
        while True:
            current = await run_in_threadpool(revision, token)
            if current is None:
                await socket.close(code=1008)
                return
            if previous is None:
                await socket.accept()
            if current != previous or ticks >= 15:
                await socket.send_json({"revision": current, "time": now()})
                ticks = 0
                previous = current
            try:
                # Receive disconnects immediately. This channel is server-to-client only.
                await asyncio.wait_for(socket.receive_text(), timeout=1)
                await socket.close(code=1008)
                return
            except asyncio.TimeoutError:
                ticks += 1
    except WebSocketDisconnect:
        pass
