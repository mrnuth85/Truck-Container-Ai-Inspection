"""Inline controls belong to a specific delivered photo and analysis run."""

import re
from pydantic import BaseModel, StrictBool
from sqlalchemy import func
from db import (
    Session,
    TelegramActionSettings,
    TelegramReply,
    Inspection,
    Photo,
    User,
    audit,
    storage,
    uid,
)
from workflow import submit


class Buttons(BaseModel):
    good: StrictBool
    bad: StrictBool
    retry: StrictBool


LABELS = {
    "good": ("👍 Good", "👍 ល្អ"),
    "bad": ("👎 Bad", "👎 មិនល្អ"),
    "retry": ("🔄 Retry", "🔄 សាកម្ដងទៀត"),
}


def settings(db):
    row = db.get(TelegramActionSettings, 1)
    return row.buttons if row else dict.fromkeys(LABELS, False)


def totals(db):
    votes = dict(
        db.query(TelegramReply.rating, func.count())
        .group_by(TelegramReply.rating)
        .all()
    )
    return dict(
        good=votes.get("good", 0),
        bad=votes.get("bad", 0),
        retry=db.query(TelegramReply).filter_by(retried=True).count(),
    )


def keyboard(db, photo, run):
    from telegram_screening import WARNINGS
    if photo.error in WARNINGS:
        return None
    enabled = settings(db)
    keys = [k for k in LABELS if enabled[k] and (photo.result or k == "retry")]
    if not keys:
        return None
    reply = TelegramReply(id=uid(), photo=photo.id, run=run, buttons=keys)
    db.add(reply)
    return {
        "inline_keyboard": [
            [
                {
                    "text": LABELS[k][photo.telegram_language != "en"],
                    "callback_data": f"sv:{k}:{reply.id}",
                }
                for k in keys
            ]
        ]
    }


def respond(data, sender):
    match = re.fullmatch(r"sv:(good|bad|retry):([0-9a-f]{32})", data or "")
    unavailable = "Unavailable · មិនអាចប្រើបានទេ"
    if not match:
        return unavailable
    key, token = match.groups()
    with Session() as db:
        reply = db.query(TelegramReply).filter_by(id=token).with_for_update().first()
        if not reply or key not in reply.buttons or not settings(db)[key]:
            return unavailable
        photo = db.get(Photo, reply.photo)
        item = db.get(Inspection, photo.inspection, with_for_update=True)
        if not item:
            return unavailable
        user = db.get(User, item.owner, with_for_update=True)
        if (
            not user.active
            or user.telegram != str(sender)
            or item.source != "telegram"
            or photo.source != "telegram"
            or item.run != reply.run
            or photo.telegram_sent_run != reply.run
        ):
            return unavailable
        km = photo.telegram_language != "en"
        if key != "retry":
            if reply.rating != key:
                reply.rating = key
                audit(db, user, "Telegram feedback", item, f"{photo.id}: {key}")
                db.commit()
            return LABELS[key][km] + (" · បានរក្សាទុក" if km else " · Saved")
        if reply.retried:
            return "បានស្នើរួចហើយ" if km else "Retry already requested"
        # submit commits the marker and new inspection together under the reply lock.
        reply.retried = True
        audit(db, user, "Telegram retry", item, photo.id)
        submit(
            db,
            user,
            [(storage / photo.id).read_bytes()],
            item.mode,
            item.purpose or "",
            vehicle=item.vehicle,
            source="telegram",
            telegram_messages=[photo.telegram_message_id],
            telegram_language=photo.telegram_language,
            bypass_cache=True,
        )
        return "កំពុងវិភាគម្ដងទៀត…" if km else "Analyzing again…"
