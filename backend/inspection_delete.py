"""Admin deletion of an explicit, bounded selection of inspections."""

from typing import Annotated

from pydantic import BaseModel, Field

from db import (
    Attempt, Event, Export, GroupDelivery, Inspection, Notice, Photo, PushDelivery,
    Repair, RepairImage, Revision, Share, Submission, TelegramConfirmation,
    TelegramReply, TelegramTiming, VisionWait, User, audit, now, storage,
)
from workflow import require


class Selection(BaseModel):
    ids: list[Annotated[int, Field(strict=True, gt=0, le=2147483647)]] = Field(
        min_length=1, max_length=50
    )


def trash_page(db, page):
    query = (db.query(Inspection, User).execution_options(include_trash=True)
             .join(User, Inspection.owner == User.id)
             .filter(Inspection.deleted_at.isnot(None)))
    total = query.count()
    rows = query.order_by(Inspection.deleted_at.desc(), Inspection.id.desc()).offset((page - 1) * 20).limit(20).all()
    admins = dict(db.query(User.id, User.email).filter(User.id.in_([i.deleted_by for i, _ in rows])).all())
    return {"total": total, "items": [
        dict(id=i.id, ref=i.ref(), status=i.status, source=i.source, purpose=i.purpose,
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
        audit(db, user, "Deleted inspection", note=item.ref())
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
