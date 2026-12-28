"""Admin trash management and scheduled expiry of inspections."""

import logging
from typing import Annotated

from pydantic import BaseModel, Field

from db import (
    Attempt, Event, Export, GroupDelivery, Inspection, Notice, Photo, PushDelivery,
    Repair, RepairImage, Revision, Share, Submission, TelegramConfirmation,
    TelegramReply, TelegramTiming, VisionWait, User, TrashSettings, audit, now, storage,
)
from workflow import ADMINS, require


DAY = 86400
RETENTION = 30 * DAY
TRASH_NOTICE = "Trash · "


class RetentionSetting(BaseModel):
    enabled: bool = Field(strict=True)


def set_retention(db, user, enabled):
    setting = db.get(TrashSettings, 1, with_for_update=True)
    if setting is None:
        setting = TrashSettings(id=1, enabled=False)
        db.add(setting)
    if setting.enabled != enabled:
        setting.enabled = enabled
        audit(db, user, "Enabled 30-day Trash cleanup" if enabled else "Disabled 30-day Trash cleanup")
    db.commit()
    return {"enabled": enabled}


class Selection(BaseModel):
    ids: list[Annotated[int, Field(strict=True, gt=0, le=2147483647)]] = Field(
        min_length=1, max_length=50
    )


def trash_page(db, page, inspection=None):
    query = (db.query(Inspection, User).execution_options(include_trash=True)
             .join(User, Inspection.owner == User.id)
             .filter(Inspection.deleted_at.isnot(None)))
    if inspection is not None:
        query = query.filter(Inspection.id == inspection)
    total = query.count()
    rows = query.order_by(Inspection.deleted_at.desc(), Inspection.id.desc()).offset((page - 1) * 20).limit(20).all()
    admins = dict(db.query(User.id, User.email).filter(User.id.in_([i.deleted_by for i, _ in rows])).all())
    setting = db.get(TrashSettings, 1)
    enabled = bool(setting and setting.enabled)
    stamp = now()
    return {"total": total, "auto_delete": enabled, "items": [
        dict(id=i.id, ref=i.ref(), status=i.status, source=i.source, purpose=i.purpose,
             purge_at=i.deleted_at + RETENTION if enabled else None,
             days_left=max(0, (i.deleted_at + RETENTION - stamp + DAY - 1) // DAY) if enabled else None,
             sender=u.telegram_name or u.email, deleted_at=i.deleted_at, deleted_by=admins.get(i.deleted_by))
        for i, u in rows
    ]}


def change_selection(db, user, selection, action):
    ids = sorted(set(selection.ids))
    if action not in ("trash", "restore", "purge"):
        raise ValueError("Unknown inspection action")
    condition = Inspection.deleted_at.is_(None) if action == "trash" else Inspection.deleted_at.isnot(None)
    items = (db.query(Inspection).execution_options(include_trash=True)
             .filter(Inspection.id.in_(ids), condition)
             .order_by(Inspection.id).with_for_update().all())
    require(len(items) == len(ids), "Selection changed. Refresh and try again.", 409)
    require(not any(i.status in ("AI_PROCESSING", "AI_PRELIMINARY_COMPLETED") for i in items),
            "An inspection is being analyzed. Wait for it to finish and try again.", 409)
    exports = db.query(Export).filter(Export.inspection.in_(ids)).with_for_update().all()
    require(not any(j.status == "processing" for j in exports),
            "A PDF is being generated. Wait for it to finish and try again.", 409)
    if action == "restore":
        # A later trip to Trash starts a new retention window.
        db.query(Notice).filter(Notice.inspection.in_(ids), Notice.message.startswith(TRASH_NOTICE)).delete(
            synchronize_session=False
        )
        for item in items:
            item.deleted_at = item.deleted_by = None
            audit(db, user, "Restored inspection", item, item.ref())
        db.commit()
        return {"restored": len(items)}
    if action == "trash":
        # Access grants and pending pushes must not reactivate on restore.
        for model in (Share, PushDelivery):
            db.query(model).filter(model.inspection.in_(ids)).delete(synchronize_session=False)
        timestamp = now()
        for item in items:
            item.deleted_at, item.deleted_by = timestamp, user.id
            audit(db, user, "Moved inspection to Trash", item, item.ref())
        db.commit()
        return {"trashed": len(items)}

    return _purge(db, items, exports, user)


def remind_expiring(db):
    # Serialize scheduler runs and setting changes. Lock the inspection rows
    # so a concurrent restore cannot leave a stale reminder behind.
    setting = db.get(TrashSettings, 1, with_for_update=True)
    if not setting or not setting.enabled:
        return 0
    cutoff = now() - RETENTION
    items = (db.query(Inspection).execution_options(include_trash=True)
             .filter(Inspection.deleted_at > cutoff, Inspection.deleted_at <= cutoff + 3 * DAY)
             .order_by(Inspection.id).with_for_update().all())
    if not items:
        return 0
    admins = [uid for uid, in db.query(User.id).filter(User.active.is_(True), User.role.in_(ADMINS))]
    # Read notices stay in history and count towards deduplication.
    sent = set(db.query(Notice.inspection, Notice.owner).filter(
        Notice.inspection.in_([item.id for item in items]), Notice.message.startswith(TRASH_NOTICE)
    ).all())
    added = 0
    for item in items:
        message = f"{TRASH_NOTICE}{item.ref()} · {item.deleted_at + RETENTION}"
        for owner in admins:
            if (item.id, owner) not in sent:
                db.add(Notice(owner=owner, inspection=item.id, message=message))
                added += 1
    return added


def purge_expired(db):
    # Serialize each bounded batch with admin changes. Never trust a queued
    # snapshot of either the setting or the original Trash timestamp.
    setting = db.get(TrashSettings, 1, with_for_update=True)
    if not setting or not setting.enabled:
        return 0
    busy = db.query(Export.inspection).filter(Export.status == "processing")
    items = (db.query(Inspection).execution_options(include_trash=True)
             .filter(Inspection.deleted_at <= now() - RETENTION,
                     Inspection.status.notin_(("AI_PROCESSING", "AI_PRELIMINARY_COMPLETED")),
                     ~Inspection.id.in_(busy))
             .order_by(Inspection.deleted_at, Inspection.id).limit(50).with_for_update().all())
    if not items:
        return 0
    exports = (db.query(Export).filter(Export.inspection.in_([i.id for i in items]))
               .with_for_update().all())
    if any(job.status == "processing" for job in exports):
        return 0
    result = _purge(db, items, exports, None)
    if result["cleanup_failed"]:
        logging.error("Trash cleanup could not unlink %s files", result["cleanup_failed"])
    return result["deleted"]


def _purge(db, items, exports, user):
    ids = [item.id for item in items]
    photos = [pid for pid, in db.query(Photo.id).filter(Photo.inspection.in_(ids))]
    repairs = db.query(Repair.id).filter(Repair.inspection.in_(ids))
    images = [pid for pid, in db.query(RepairImage.id).filter(RepairImage.repair.in_(repairs))]
    paths = [storage / key for key in photos + images]
    paths.extend(storage / (j.id + suffix) for j in exports for suffix in (".pdf", ".partial"))
    for model in (Attempt, Revision, TelegramTiming, TelegramReply, GroupDelivery, VisionWait):
        db.query(model).filter(model.photo.in_(photos)).delete(synchronize_session=False)
    db.query(RepairImage).filter(RepairImage.repair.in_(repairs)).delete(synchronize_session=False)
    for model in (Share, Notice, PushDelivery, Submission, TelegramConfirmation, Export, Repair, Photo):
        db.query(model).filter(model.inspection.in_(ids)).delete(synchronize_session=False)
    # Keep the audit trail while removing references to deleted rows.
    db.query(Event).filter(Event.inspection.in_(ids)).update({Event.inspection: None}, synchronize_session=False)
    for item in items:
        audit(db, user, "Deleted inspection" if user else "Expired after 30 days in Trash", note=item.ref())
    db.query(Inspection).filter(Inspection.id.in_(ids), Inspection.deleted_at.isnot(None)).delete(synchronize_session=False)
    db.commit()

    # Never remove evidence before the database transaction succeeds.
    failed = 0
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            failed += 1
    return {"deleted": len(ids), "cleanup_failed": failed}
