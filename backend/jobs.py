from telegram_config import configuration
import telegram_album
import telegram_group
from db import Export, storage, PushDelivery
import asyncio
import time
from telegram_results import (
    deliver,
    delete_confirmation,
    warm_connection,
    show_retry_time,
)
from db import TelegramConfirmation, TelegramTiming, VisionWait
from celery import Celery
from db import Session, Inspection, Photo, User, now, uid, env, audit
import quick_view
from pipeline import process, locked

app = Celery("sv", broker=env["REDIS_URL"])
app.conf.update(
    broker_transport_options={"global_keyprefix": "sv:", "visibility_timeout": 1800},
    task_default_queue="sv.analysis",
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "jobs.cleanup_trash": {"queue": "sv.exports"},
        "jobs.export_pdf": {"queue": "sv.exports"},
        "jobs.prepare_reply": {"queue": "sv.notifications"},
        "jobs.browser_alerts": {"queue": "sv.notifications"},
        "jobs.group_send": {"queue": "sv.notifications"},
        "jobs.notify": {"queue": "sv.notifications"},
        "jobs.recover": {"queue": "sv.notifications"},
    },
    beat_schedule={
        "recover": {"task": "jobs.recover", "schedule": 30.0},
        "cleanup-trash": {"task": "jobs.cleanup_trash", "schedule": 300.0},
    },
)


@app.task
def cleanup_trash():
    from inspection_delete import purge_expired, remind_expiring

    with Session() as db:
        deleted = purge_expired(db)
    with Session.begin() as db:
        remind_expiring(db)
    return deleted


@app.task
def prepare_reply():
    warm_connection()


@app.task(time_limit=1200)
def analyze(id, run):
    asyncio.run(process(id, run))
    notify.delay(id, run)


@app.task
def browser_alerts(inspection=None):
    from browser_push import deliver

    deliver(inspection)


@app.task
def group_send(pid):
    telegram_group.deliver(pid)


def queued_inspections(db):
    """Dispatch at most one deferred inspection per route per scheduler tick."""
    from routing import route, settings
    from vision import route_key

    selected, resumed, active = [], set(), {}
    stamp = now()
    policy = settings(db)
    for item in (db.query(Inspection)
                 .filter(Inspection.status == "AI_QUEUED", Inspection.changed < stamp - 30)
                 .order_by(Inspection.id)):
        waits = db.query(VisionWait).join(Photo).filter(Photo.inspection == item.id).all()
        if waits:
            if item.mode not in active:
                active[item.mode] = {route_key(p) for p in route(db, item.mode, policy)}
            keys = active[item.mode]
            if all(w.route in keys and w.due > stamp for w in waits):
                continue
            if resumed.intersection(keys):
                continue
            resumed.update(keys)
        selected.append((item.id, item.run))
        if len(selected) >= 100:
            break
    return selected


def update_wait_receipt(db, item):
    receipt = db.get(TelegramConfirmation, item.id)
    if not receipt or receipt.delivered or item.source != "telegram":
        return False
    wait = (db.query(VisionWait).join(Photo).filter(Photo.inspection == item.id)
            .order_by(VisionWait.due).first())
    user = db.get(User, item.owner)
    if not wait or wait.due <= now() or not user.active or user.telegram != str(receipt.chat_id):
        return False
    enabled, token, _, _ = configuration(db)
    if not enabled or not token:
        return False
    updated = show_retry_time(token, receipt, item.ref(), wait.due)
    print(f"telegram_wait inspection={item.id} message={receipt.message_id} updated={updated}", flush=True)
    return updated


@app.task
def recover():
    with Session() as db:
        group_photos = telegram_group.pending(db)
    for pid in group_photos:
        group_send.delay(pid)
    with Session.begin() as db:
        for item in (
            db.query(Inspection)
            .filter(
                Inspection.status.in_(["AI_PROCESSING", "AI_PRELIMINARY_COMPLETED"]),
                Inspection.changed < now() - 1260,
            )
            .with_for_update()
            .limit(50)
        ):
            item.run = uid()
            item.status = "AI_QUEUED"
            item.changed = now()
            audit(db, None, "AI_QUEUED", item, "Recovered expired worker lease")
        pending = queued_inspections(db)
        notifications = [
            (i.id, i.run)
            for i in db.query(Inspection)
            .filter(
                Inspection.source == "telegram",
                Inspection.notified.is_(False),
                Inspection.status.in_(["AI_COMPLETED", "FAILED", "PARTIAL"]),
            )
            .limit(100)
        ]
    with Session.begin() as db:
        # Telegram only permits deletion within 48 hours.
        db.query(TelegramConfirmation).filter(
            TelegramConfirmation.created < now() - 48 * 3600
        ).delete()
        cleanups = [
            r.inspection
            for r in db.query(TelegramConfirmation).filter_by(delivered=True).limit(100)
        ]
        for job in db.query(Export).filter(Export.created < now() - 86400).limit(100):
            for suffix in (".pdf", ".partial"):
                (storage / (job.id + suffix)).unlink(missing_ok=True)
            db.delete(job)
        db.query(Export).filter(
            Export.status == "processing", Export.updated < now() - 600
        ).update({"status": "queued"})
        exports = [
            j.id
            for j in db.query(Export).join(Inspection, Inspection.id == Export.inspection)
            .filter(Export.status == "queued", Export.updated < now() - 30)
            .limit(50)
        ]
        pending_push = (
            db.query(PushDelivery.id).filter(PushDelivery.due <= now()).first()
        )
    if pending_push:
        browser_alerts.delay()
    for key in exports:
        export_pdf.delay(key)
    for args in pending:
        analyze.delay(*args)
    for args in notifications:
        notify.delay(*args)
    for inspection in cleanups:
        cleanup_confirmation(inspection)


def cleanup_confirmation(inspection):
    # Cleanup has its own transaction. A failed deletion cannot resend the result.
    with Session.begin() as db:
        receipt = (
            db.query(TelegramConfirmation)
            .filter_by(inspection=inspection, delivered=True)
            .with_for_update()
            .first()
        )
        if not receipt:
            return
        enabled, token, _, _ = configuration(db)
        if enabled and token and delete_confirmation(token, receipt):
            db.delete(receipt)


def notify_video(id, run):
    """Send one step of a video's album. None: not a video. True: call again."""
    with Session.begin() as db:
        item = locked(db, id, run)
        if (
            not item
            or item.source != "telegram"
            or item.notified
            or item.status not in ("AI_COMPLETED", "PARTIAL")
            or not (frames := telegram_album.video_frames(db, id))
        ):
            return None
        user = db.get(User, item.owner)
        enabled, token, _, _ = configuration(db)
        if not enabled or not user.active or not user.telegram or not token:
            return False
        sent, marked, last = telegram_album.next_step(
            token, user.telegram, frames, run, item.ref()
        )
        if not sent:
            return False
        warnings = []
        for frame in marked:
            frame.telegram_sent_run = frame.telegram_driver_run = run
            if telegram_group.queue_warning(db, frame):
                warnings.append(frame.id)
        receipt = db.get(TelegramConfirmation, id) if last else None
        cleanup = (
            receipt is not None
            and str(receipt.chat_id) == user.telegram
            and not receipt.delivered
        )
        if cleanup:
            receipt.delivered = True
        if last:
            item.notified = True
    for photo_id in warnings:
        telegram_group.schedule(photo_id)
    if cleanup:
        cleanup_confirmation(id)
    return not last


@app.task
def notify(id, run):
    # Commit each successful photo before attempting the next one. The scheduler
    # can retry an interrupted album without resending the completed photos.
    while True:
        if (more := notify_video(id, run)) is not None:
            if more:
                continue
            return
        with Session.begin() as db:
            item = locked(db, id, run)
            if item and item.status == "AI_QUEUED":
                update_wait_receipt(db, item)
                return
            if (
                not item
                or item.source != "telegram"
                or item.notified
                or item.status not in ("AI_COMPLETED", "FAILED", "PARTIAL")
            ):
                return
            user = db.get(User, item.owner)
            enabled, token, _, _ = configuration(db)
            if not enabled or not user.active or not user.telegram or not token:
                return
            pending = (
                db.query(Photo)
                .filter_by(inspection=id, source="telegram")
                .filter(
                    (Photo.telegram_sent_run.is_(None))
                    | (Photo.telegram_sent_run != run)
                )
                .order_by(Photo.telegram_message_id, Photo.id)
                .limit(2)
                .all()
            )
            if not pending:
                item.notified = True
                return
            photo = pending[0]
            last = len(pending) == 1
            timing = db.get(TelegramTiming, photo.id)
            if timing and timing.run != run:
                timing = None
            from telegram_actions import keyboard

            photo.reply_markup = keyboard(db, photo, run)
            if photo.result and (viewer := quick_view.button(db, item, photo)):
                if photo.reply_markup:
                    photo.reply_markup["inline_keyboard"].extend(viewer["inline_keyboard"])
                else:
                    photo.reply_markup = viewer
            sending = time.time()
            sent = deliver(token, user.telegram, photo, item.ref(), "")
            sent_ms = time.time_ns() // 1_000_000
            if timing and sent == "sendPhoto":
                # Both contents were accepted in the same sendPhoto request.
                timing.image_ms = timing.driver_ms = sent_ms
                timing.driver_start_ms = None
            print(
                f"telegram_result inspection={id} language={photo.telegram_language} method={sent} combined=1 boxes={sum(bool(d.get('bounding_box')) for d in (photo.result or {}).get('damages', []))} sending={sending:.3f} end={sent_ms / 1000:.3f}",
                flush=True,
            )
            if not sent:
                db.rollback()
                return
            photo.telegram_sent_run = run
            warn_group = telegram_group.queue_warning(db, photo)
            receipt = db.get(TelegramConfirmation, id) if last else None
            cleanup = (
                receipt is not None
                and str(receipt.chat_id) == user.telegram
                and not receipt.delivered
            )
            if cleanup:
                receipt.delivered = True
            photo.telegram_driver_run = run
            if last:
                item.notified = True
        if warn_group:
            telegram_group.schedule(photo.id)
        if cleanup:
            cleanup_confirmation(id)
        if last:
            return


@app.task(time_limit=480)
def export_pdf(key):
    from pdf_export import generate

    generate(key)
