from routing import route, settings
import asyncio
import time
import httpx
from db import Session, Photo, Inspection, Attempt, GroupDelivery, now
from workflow import move
from vision import detect
import telegram_group


def locked(db, id, run):
    return db.query(Inspection).filter_by(id=id, run=run).with_for_update().first()


async def process(id, run):
    with Session.begin() as db:
        item = locked(db, id, run)
        if not item or item.status != "AI_QUEUED":
            return
        move(db, item, "AI_PROCESSING")
        mode = item.mode
        bypass_cache = item.bypass_cache
        policy = settings(db)
        providers = route(db, mode, policy)
        photos = db.query(Photo).filter_by(inspection=id).all()
        group_photos = (
            {
                pid
                for (pid,) in db.query(GroupDelivery.photo)
                .join(Photo)
                .filter(Photo.inspection == id, GroupDelivery.due.isnot(None))
            }
            if item.source == "telegram"
            else set()
        )
        if not providers:
            item.error = (
                "Check vision provider configuration or availability for " + mode
            )
            move(db, item, "FAILED")
            return
    if item.source == "telegram" and mode == "FAST":
        print(
            f"fast_start inspection={id} photos={len(photos)} worker={time.time():.3f}",
            flush=True,
        )
    gate = asyncio.Semaphore(policy.concurrency)
    async with httpx.AsyncClient(
        timeout=60, trust_env=False, follow_redirects=False
    ) as client:

        async def one(photo):
            async with gate:
                try:
                    return await detect(
                        client, photo, mode, providers, bypass_cache, policy
                    )
                except Exception:
                    return photo.id, None, []

        tasks = [asyncio.create_task(one(p)) for p in photos]
        successes = 0
        for future in asyncio.as_completed(tasks):
            pid, result, attempts = await future
            with Session.begin() as db:
                item = locked(db, id, run)
                if not item or item.status == "CANCELLED":
                    for task in tasks:
                        task.cancel()
                    return
                photo = db.get(Photo, pid)
                db.add_all([Attempt(**a) for a in attempts])
                if result:
                    photo.result = result
                    photo.provider = attempts[-1]["provider"]
                    photo.model = attempts[-1]["model"]
                    photo.duration_ms = sum(a["duration_ms"] for a in attempts)
                    if photo.source == "telegram" and mode == "FAST":
                        outcome = attempts[-1]["outcome"]
                        print(
                            f"fast_ready inspection={id} outcome={outcome} provider_ms={photo.duration_ms} ready={time.time():.3f}",
                            flush=True,
                        )
                    successes += 1
                    if successes == 1:
                        move(db, item, "AI_PRELIMINARY_COMPLETED")
                else:
                    group_photos.discard(pid)
                    photo.error = (
                        attempts[-1]["outcome"]
                        if attempts
                        else "Image processing failed"
                    )
                item.changed = now()
    with Session.begin() as db:
        item = locked(db, id, run)
        if not item or item.status == "CANCELLED":
            return
        if successes < len(photos):
            item.error = (
                "Some images could not be analyzed. Check provider settings and retry."
            )
        move(
            db,
            item,
            (
                "AI_COMPLETED"
                if successes == len(photos)
                else "PARTIAL" if successes else "FAILED"
            ),
        )
    # Publish only after the complete album and final status have committed.
    if item.status in telegram_group.RESULT_STATUSES:
        for pid in group_photos:
            telegram_group.schedule(pid)
