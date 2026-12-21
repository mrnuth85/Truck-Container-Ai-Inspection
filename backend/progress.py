"""Stream progress without holding a database connection between events."""

import asyncio
import json
from functools import lru_cache
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine
from db import Inspection, Photo, Login, User, engine, now
from workflow import ADMINS


@lru_cache
def async_engine():
    return create_async_engine(
        engine.url.set(drivername="mysql+aiomysql"),
        pool_pre_ping=True,
        pool_recycle=900,
    )


def query(id, session_id):
    return (
        select(
            Inspection.status,
            Inspection.owner,
            Inspection.department,
            User.id,
            User.role,
            User.department,
            select(func.count(Photo.id))
            .where(
                Photo.inspection == id,
                (Photo.provider.is_not(None) | Photo.error.is_not(None)),
            )
            .scalar_subquery(),
        )
        .select_from(Inspection)
        .join(Login, Login.id == session_id)
        .join(User, User.id == Login.user)
        .where(Inspection.id == id, Login.expires > now(), User.active.is_(True))
    )


async def stream(id, session_id):
    previous = None
    for tick in range(300):
        async with async_engine().connect() as conn:
            row = (await conn.execute(query(id, session_id))).first()
        if not row:
            return
        status, owner, dep, user, role, department, done = row
        if role not in ADMINS and (
            owner != user if role in ("driver", "inspector") else dep != department
        ):
            return
        event = json.dumps({"status": status, "done": done})
        if event != previous:
            yield "data: " + event + "\n\n"
            previous = event
        elif tick % 15 == 0:
            yield ": keepalive\n\n"
        if status not in ("AI_QUEUED", "AI_PROCESSING", "AI_PRELIMINARY_COMPLETED"):
            return
        await asyncio.sleep(1)
