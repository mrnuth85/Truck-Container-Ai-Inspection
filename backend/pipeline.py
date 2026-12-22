from routing import route, settings
import asyncio
import time
import httpx
from db import Session, Photo, Inspection, Attempt, GroupDelivery, VisionWait, now, audit
from workflow import move
from vision import detect, route_key
import telegram_group
from telegram_screening import WARNINGS


def locked(db, id, run):
    return db.query(Inspection).filter_by(id=id, run=run).with_for_update().first()


async def process(id, run):
    with Session.begin() as db:
        item = locked(db, id, run)
        if not item or item.status != "AI_QUEUED":
            return
        mode = item.mode
        bypass_cache = item.bypass_cache
        policy = settings(db)
        providers = route(db, mode, policy)
        photos = db.query(Photo).filter_by(inspection=id).all()
        waits = {w.photo: w for w in db.query(VisionWait).join(Photo).filter(Photo.inspection == id)}
        provider_keys = {route_key(p) for p in providers}
        pending_photos = [p for p in photos if not p.result and not p.error]
        ready = [p for p in pending_photos if p.id not in waits
                 or waits[p.id].route not in provider_keys or waits[p.id].due <= now()]
        if pending_photos and not ready:
            item.changed = now()
            return
        move(db, item, "AI_PROCESSING")
        item.error = None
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
            selected, limits = providers, policy
            wait = waits.get(photo.id)
            if wait and wait.route in provider_keys:
                selected = [p for p in providers if route_key(p) == wait.route]
                limits = policy.model_copy(update={"retries": max(0, policy.retries - wait.used)})
            async with gate:
                try:
                    return await detect(
                        client, photo, mode, selected, bypass_cache or bool(wait), limits
                    )
                except Exception:
                    return photo.id, None, []

        # Reuse finished results during a deferred album or recovered lease.
        tasks = [asyncio.create_task(one(p)) for p in ready]
        successes = sum(bool(p.result) for p in photos)
        blocked = sum(p.error in WARNINGS for p in photos)
        group_photos.difference_update(p.id for p in photos if p.error)
        if successes:
            with Session.begin() as db:
                item = locked(db, id, run)
                if not item or item.status != "AI_PROCESSING":
                    for task in tasks:
                        task.cancel()
                    return
                move(db, item, "AI_PRELIMINARY_COMPLETED")
        for future in asyncio.as_completed(tasks):
            pid, result, attempts = await future
            with Session.begin() as db:
                item = locked(db, id, run)
                if not item or item.status == "CANCELLED":
                    for task in tasks:
                        task.cancel()
                    return
                photo = db.get(Photo, pid)
                due = attempts[-1].pop("retry_at", None) if attempts else None
                previous = db.get(VisionWait, pid)
                if due:
                    key = route_key(providers[-1])
                    if previous and previous.route in provider_keys:
                        key = previous.route
                    used = previous.used if previous and previous.route == key else 0
                    used += sum(a["outcome"] != "RateLimit" and a["provider"] == attempts[-1]["provider"]
                                for a in attempts)
                    db.merge(VisionWait(photo=pid, due=due, route=key, used=used))
                    db.add_all([Attempt(**a) for a in attempts if a["outcome"] != "RateLimit"])
                    item.changed = now()
                    continue
                if previous:
                    db.delete(previous)
                db.add_all([Attempt(**a) for a in attempts])
                if photo.source == "telegram" and result and result.get("telegram_screen") != "allow":
                    result = None
                    reason = "UnverifiedPhoto"
                else:
                    reason = attempts[-1]["outcome"] if attempts else photo.error or "Image processing failed"
                if result:
                    photo.error = None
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
                    photo.result = None
                    photo.error = reason
                    if reason in WARNINGS:
                        blocked += 1
                        delivery = db.get(GroupDelivery, pid)
                        if delivery:
                            delivery.due = None
                            delivery.error = reason
                item.changed = now()
    with Session.begin() as db:
        item = locked(db, id, run)
        if not item or item.status == "CANCELLED":
            return
        pending = db.query(VisionWait).join(Photo).filter(Photo.inspection == id).order_by(VisionWait.due).first()
        if pending:
            item.status = "AI_QUEUED"
            item.changed = now()
            item.error = "Rate limited. Automatic retry after " + time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(pending.due))
            audit(db, None, "AI_QUEUED", item, item.error)
            return
        if blocked:
            item.error = f"{blocked} Telegram photo(s) withheld by image screening."
        elif successes < len(photos):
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
