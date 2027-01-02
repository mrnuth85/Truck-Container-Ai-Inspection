"""Send one video's results as albums followed by a single summary."""
import json

import httpx

from db import Photo
from driver_advice import advice
from telegram_config import API_BASE
from telegram_results import (
    LEVELS, annotated, findings, localized, number, reply_context, short, telegram_client,
)

ALBUM = 10  # Telegram's maximum pictures in one album


def video_frames(db, inspection):
    """All photos of a single-video inspection, or [] for anything else."""
    photos = (
        db.query(Photo)
        .filter_by(inspection=inspection, source="telegram")
        .order_by(Photo.sha)
        .all()
    )
    # Only a video gives several photos the same Telegram message.
    if len(photos) < 2:
        return []
    # Inappropriate content keeps its own warning, and an all-failed video its replies.
    if any(p.error == "InappropriatePhoto" for p in photos) or not any(p.result for p in photos):
        return []
    return photos


def caption(photo, position, total, ref):
    km = photo.telegram_language != "en"
    lines = [f"{ref} · {number(position, km)}/{number(total, km)}"]
    items = findings(photo)
    for n, d in enumerate(items[:4], 1):
        label = d.get("damage_type")
        if not localized(label, km):
            label = "ចំណុចខូច" if km else "Damage"
        level = LEVELS[d["severity"]][0] if km else d["severity"].title()
        lines.append(f"{number(n, km)}. {short(label, 40)} · {level}")
    if len(items) > 4:
        rest = len(items) - 4
        lines.append(f"នៅសល់ {number(rest, km)} ចំណុចទៀត។" if km else f"{rest} more findings.")
    if not items:
        lines.append("មិនឃើញការខូចខាតក្នុងរូបនេះទេ។" if km else "No damage seen in this picture.")
    return "\n".join(lines)


def summary(photos, ref):
    km = photos[0].telegram_language != "en"
    checked = [p for p in photos if p.result]
    order = list(LEVELS)  # worst first
    lines = [f"AI · {ref}", advice([p.result for p in photos], km), ""]
    for level in order:
        where = [
            number(i, km)
            for i, p in enumerate(checked, 1)
            if any(d["severity"] == level for d in findings(p))
        ]
        if where:
            name = LEVELS[level][0] if km else level.title()
            lines.append(f"{name} · {'រូបទី' if km else 'pictures'} {', '.join(where)}")
    if missed := len(photos) - len(checked):
        lines.append(
            f"⚠️ រូបភាព {number(missed, km)} មិនបានពិនិត្យទេ។"
            if km else f"⚠️ {missed} pictures were not checked."
        )
    return "\n".join(lines)


def post(token, method, data, files=None):
    try:
        response = telegram_client().post(
            f"{API_BASE}/bot{token}/{method}", data=data, files=files, timeout=90
        )
        return response.is_success and response.json().get("ok") is True
    except (httpx.HTTPError, ValueError):
        # The URL contains the token, so never log it.
        return False


def send_album(token, chat, batch, start, total, ref):
    """Send 1 to 10 annotated pictures. `start` is the number of the first one."""
    files, media = {}, []
    try:
        for i, photo in enumerate(batch):
            files[f"p{i}"] = (f"{i}.jpg", annotated(photo), "image/jpeg")
            media.append({
                "type": "photo",
                "media": f"attach://p{i}",
                "caption": caption(photo, start + i, total, ref),
            })
    except OSError:
        return False
    data = reply_context(chat, batch[0])
    if len(batch) == 1:  # an album needs at least two pictures
        data["caption"] = media[0]["caption"]
        return post(token, "sendPhoto", data, {"photo": files["p0"]})
    data["media"] = json.dumps(media, ensure_ascii=False)
    return post(token, "sendMediaGroup", data, files)


def send_summary(token, chat, photos, ref):
    data = reply_context(chat, photos[0])
    data["text"] = summary(photos, ref)
    return post(token, "sendMessage", data)


def next_step(token, chat, photos, run, ref):
    """Send the next album or the summary. Returns (sent, photos_to_mark, finished)."""
    checked = [p for p in photos if p.result]
    waiting = [p for p in checked if p.telegram_sent_run != run]
    if waiting:
        size = min(ALBUM, len(waiting))
        if len(waiting) - size == 1:  # never leave a single picture for the last album
            size -= 1
        batch = waiting[:size]
        start = len(checked) - len(waiting) + 1
        return send_album(token, chat, batch, start, len(checked), ref), batch, False
    rest = [p for p in photos if p.telegram_sent_run != run]
    return send_summary(token, chat, photos, ref), rest, True


def send_to_group(pid):
    """Send a video to the report group as albums. False: not a video picture."""
    import logging

    import telegram_group as group
    from db import GroupDelivery, Inspection, Session, TelegramGroup, User, now
    from telegram_config import configuration
    from telegram_screening import approved

    with Session.begin() as db:
        photo = db.get(Photo, pid)
        item = photo and db.get(Inspection, photo.inspection)
        if not item or item.status not in group.RESULT_STATUSES or not approved(photo):
            return False  # rejected pictures keep their own group warning
        frames = video_frames(db, item.id)
        if not frames:
            return False
        checked = [p for p in frames if p.result]
        # Lock every row in one fixed order, so two tasks cannot send the same album.
        rows = {
            row.photo: row
            for row in db.query(GroupDelivery)
            .filter(GroupDelivery.photo.in_([p.id for p in checked]))
            .order_by(GroupDelivery.photo)
            .with_for_update()
        }
        waiting = [
            p for p in checked
            if p.id in rows and not rows[p.id].flagged and rows[p.id].due is not None
            and approved(p)
        ]
        if not waiting or pid not in [p.id for p in waiting]:
            return True
        cfg = db.get(TelegramGroup, 1)
        user = db.get(User, item.owner)
        enabled, token, _, _ = configuration(db)
        if (
            not cfg or not cfg.enabled or not cfg.alerts or not enabled or not user.active
            or str(cfg.bot) != token.partition(":")[0]
            or any(
                rows[p.id].revision != cfg.revision or str(rows[p.id].sender) != user.telegram
                for p in waiting
            )
        ):
            for p in waiting:
                rows[p.id].due = None
            return True
        if any(rows[p.id].due > now() for p in waiting):
            return True  # waiting before a retry
        chat, sender, ref = cfg.chat, group.sender_name(user), item.ref()
        while waiting:
            size = min(ALBUM, len(waiting))
            if len(waiting) - size == 1:
                size -= 1
            batch, waiting = waiting[:size], waiting[size:]
            files, media = {}, []
            try:
                for i, p in enumerate(batch):
                    files[f"p{i}"] = (f"{i}.jpg", annotated(p), "image/jpeg")
                    media.append({
                        "type": "photo",
                        "media": f"attach://p{i}",
                        "caption": caption(p, checked.index(p) + 1, len(checked), ref),
                    })
            except OSError:
                sent = False
            else:
                # Group messages never quote the private chat.
                if len(batch) == 1:
                    data = {"chat_id": chat, "caption": media[0]["caption"]}
                    sent = post(token, "sendPhoto", data, {"photo": files["p0"]})
                else:
                    data = {"chat_id": chat, "media": json.dumps(media, ensure_ascii=False)}
                    sent = post(token, "sendMediaGroup", data, files)
            if not sent:
                for p in batch + waiting:
                    row = rows[p.id]
                    row.attempts += 1
                    row.error = "album failed"
                    row.due = None if row.attempts >= 6 else now() + 2**row.attempts
                logging.warning("Group album failed for inspection %s", item.id)
                return True
            for p in batch:
                row = rows[p.id]
                row.flagged, row.flagged_ms = 1, now() * 1000  # sent
                row.due, row.error = None, None
        text = f"👤 {sender}\n{summary(frames, ref)}"
        if not any(post(token, "sendMessage", {"chat_id": chat, "text": text}) for _ in range(3)):
            logging.warning("Group summary failed for inspection %s", item.id)
    return True
