"""Private uploads only. Keep group delivery independent from driver replies."""

from telegram_config import API_BASE
import quick_view
import json
import logging
import re
import time

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import func

from db import (
    GroupDelivery,
    Inspection,
    Photo,
    Session,
    TelegramGroup,
    User,
    audit,
    now,
    env,
    uid,
)
from telegram_config import configuration

RESULT_STATUSES = ("AI_COMPLETED", "PARTIAL")


class Destination(BaseModel):
    chat: str = Field(pattern=r"^-[1-9][0-9]{0,15}$")


class Settings(Destination):
    enabled: StrictBool
    alerts: StrictBool


def verify(db, chat):
    enabled, token, _, _ = configuration(db)
    if not enabled or not token:
        raise HTTPException(409, "Enable your Telegram bot first.")
    try:
        bot = int(token.partition(":")[0])
        with httpx.Client(timeout=6, trust_env=False) as client:

            def fetch(method, **args):
                r = client.post(
                    f"{API_BASE}/bot{token}/{method}",
                    json={"chat_id": chat, **args},
                )
                if not r.is_success or not r.json().get("ok"):
                    raise HTTPException(
                        422, "Check the group ID and add the bot to the group."
                    )
                return r.json()["result"]

            group = fetch("getChat")
            if group["id"] != chat or group["type"] not in ("group", "supergroup"):
                raise HTTPException(422, "Select a Telegram group or supergroup.")
            member = fetch("getChatMember", user_id=bot)
            status = member["status"]
            rights = member if status == "restricted" else group.get("permissions", {})
            if status not in ("administrator", "creator") and (
                not (
                    status == "member"
                    or status == "restricted"
                    and member.get("is_member")
                )
                or not rights.get("can_send_photos")
            ):
                raise HTTPException(422, "Allow the bot to send photos.")
            return dict(title=group["title"], bot=bot)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise HTTPException(502, "Telegram group check failed. Try again.") from None


def save(db, data, user):
    chat = int(data.chat)
    row = db.get(TelegramGroup, 1)
    # Pausing must work even if Telegram is offline.
    if not data.enabled and row and row.chat == chat:
        row.enabled = False
        row.alerts = data.alerts
        row.revision = uid()
    else:
        checked = verify(db, chat)
        if not row or (row.chat, row.bot, row.enabled) != (
            chat,
            checked["bot"],
            data.enabled,
        ):
            row = db.merge(
                TelegramGroup(
                    id=1, chat=chat, enabled=data.enabled, revision=uid(), **checked
                )
            )
        row.title = checked["title"]
        row.alerts = data.alerts
    audit(db, user, "Telegram group saved", note=data.model_dump_json())
    db.commit()
    return dict(title=row.title)


def settings(db, token):
    row = db.get(TelegramGroup, 1)
    if not row:
        return dict(chat="", title="", enabled=False, alerts=True, focus=[])
    counts = (
        db.query(
            func.count(GroupDelivery.forwarded),
            func.count(GroupDelivery.flagged),
            func.count(GroupDelivery.error),
        )
        .filter_by(revision=row.revision)
        .one()
    )
    return dict(
        chat=str(row.chat),
        title=row.title,
        enabled=row.enabled,
        alerts=row.alerts,
        focus=[],
        forwarded=counts[0],
        flagged=counts[1],
        errors=counts[2],
        changed=str(row.bot) != token.partition(":")[0],
    )


def schedule(pid):
    try:
        from jobs import group_send

        group_send.apply_async(args=[pid], retry=False)
    except Exception:
        logging.warning("Group dispatch deferred for photo %s", pid)


def queue_warning(db, photo):
    # Only queue newly acknowledged rejections, never backfill historical uploads.
    if photo.error != "UnrelatedPhoto" or photo.result:
        return False
    row = db.get(GroupDelivery, photo.id)
    if not row or row.flagged or row.forwarded or row.error != "UnrelatedPhoto":
        return False
    row.error = None
    row.due = now()
    return True


def pending(db):
    return [
        pid
        for (pid,) in db.query(GroupDelivery.photo)
        .join(Photo)
        .join(Inspection, Inspection.id == Photo.inspection)
        .filter(
            GroupDelivery.due <= now(),
            GroupDelivery.flagged.is_(None),
            (
                Inspection.status.in_(RESULT_STATUSES)
                & Photo.error.is_(None)
                & (Photo.result["telegram_screen"].as_string() == "allow")
            ) | (
                Inspection.status.in_(("FAILED", "PARTIAL"))
                & (Photo.error == "UnrelatedPhoto")
                & (Photo.telegram_sent_run == Inspection.run)
            ),
        )
        .order_by(GroupDelivery.due)
        .limit(100)
    ]


def public_handle(user):
    username = (user.telegram_username or "").removeprefix("@")
    return "@" + username if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", username) else None


def sender_name(user):
    name = " ".join((user.telegram_name or "").split())
    if not name:
        return public_handle(user) or "Telegram"
    return name if len(name) <= 100 else name[:99] + "…"


def group_fields(item, photo, user, viewer):
    from telegram_results import caption

    sender = sender_name(user)
    if photo.error == "UnrelatedPhoto":
        from datetime import datetime, timedelta, timezone
        from telegram_screening import WARNINGS

        local = datetime.fromtimestamp(item.created, timezone(timedelta(hours=7)))
        text = (
            f"#{item.ref()}\n👤 អ្នកផ្ញើ · {sender}\n🕒 {local:%d/%m/%Y %H:%M}\n\n"
            "⚠️ ការព្រមានអំពីការបំពានលើគោលការណ៍ផ្ញើរូបភាព\n"
            + WARNINGS["UnrelatedPhoto"].removeprefix("⚠️ ")
            + "\nសូមផ្ញើតែរូបថតរថយន្ត ឬទូកុងតឺន័រសម្រាប់ការត្រួតពិនិត្យប៉ុណ្ណោះ។"
        )
        viewer = None
    else:
        text = caption(photo, item.ref(), sender=sender, submitted_at=item.created)
    reference = text.splitlines()[0]
    # A single code entity prevents Telegram from linking the hashtag or numeric suffix.
    entities = [{"type": "code", "offset": 0, "length": len(reference.encode("utf-16-le")) // 2}]
    if handle := public_handle(user):
        # Telegram measures offsets in UTF-16 code units, including the avatar emoji.
        line = text.split("\n", 2)[1]
        prefix = reference + "\n" + line.removesuffix(sender)
        entities.append({
            "type": "text_link",
            "offset": len(prefix.encode("utf-16-le")) // 2,
            "length": len(sender.encode("utf-16-le")) // 2,
            "url": "https://t.me/" + handle[1:],
        })
    fields = dict(caption=text, caption_entities=json.dumps(entities))
    if viewer:
        fields["reply_markup"] = json.dumps(viewer, ensure_ascii=False)
    return fields


def deliver(pid, *, recover_skipped=False):
    from telegram_results import annotated, telegram_client
    from telegram_screening import approved

    import telegram_album

    if not recover_skipped and telegram_album.send_to_group(pid):
        return
    with Session.begin() as db:
        row = db.query(GroupDelivery).filter_by(photo=pid).with_for_update().first()
        if not row or row.flagged:
            return
        if recover_skipped:
            # Explicit single-photo recovery only. Never replay pending or ambiguous sends.
            if row.due is not None or row.forwarded or row.error or row.attempts:
                return
        elif row.due is None or row.due > now():
            return
        cfg = db.get(TelegramGroup, 1)
        photo = db.get(Photo, pid)
        item = db.get(Inspection, photo.inspection)
        # Also guard redelivered tasks and the periodic recovery worker.
        if not item:
            return
        warning = (
            not recover_skipped and item.status in ("FAILED", "PARTIAL")
            and photo.error == "UnrelatedPhoto" and not photo.result
            and photo.telegram_sent_run == item.run
        )
        if not warning and (item.status not in RESULT_STATUSES or not approved(photo)):
            return
        user = db.get(User, item.owner)
        enabled, token, _, _ = configuration(db)
        if (
            not cfg
            or not cfg.enabled
            or cfg.revision != row.revision
            or not enabled
            or str(cfg.bot) != token.partition(":")[0]
            or not user.active
            or str(row.sender) != user.telegram
            or item.source != "telegram"
            or photo.source != "telegram"
        ):
            row.due = None
            return
        # A standalone result must never quote or forward private chat content.
        if not cfg.alerts:
            row.due = None
            row.error = None
            return
        method = "sendPhoto"
        viewer = None if warning else quick_view.button(db, item, photo)
        if not warning and not viewer and env.get("TELEGRAM_QUICK_VIEW_URL") == "quick-tunnel" and row.attempts < 5:
            row.attempts += 1
            row.error = "Quick View tunnel unavailable"
            row.due = now() + 15
            return
        data = dict(chat_id=cfg.chat, **group_fields(item, photo, user, viewer))
        delay = 0
        code = 0
        try:
            # Without findings this re-encodes the warning photo without EXIF or boxes.
            jpeg = annotated(photo)
            response = telegram_client().post(
                f"{API_BASE}/bot{token}/{method}",
                data=data,
                files={"photo": ("inspection.jpg", jpeg, "image/jpeg")},
                timeout=25,
            )
            accepted_ms = time.time_ns() // 1_000_000
            code = response.status_code
            body = response.json()
            if response.is_success and body.get("ok"):
                message = body["result"]
                mid = message["message_id"]
                # Verify Telegram's returned message without logging names or bearer URLs.
                delivered = message.get("reply_markup") or {}
                rows = delivered.get("inline_keyboard") or []
                expected_entities = json.loads(data["caption_entities"])
                print(
                    f"group_receipt inspection={item.id} message={mid} "
                    f"destination={message.get('chat', {}).get('id') == cfg.chat} "
                    f"photo={bool(message.get('photo'))} "
                    f"caption_match={message.get('caption') == data['caption']} "
                    f"quick_view={bool(viewer) and rows == viewer['inline_keyboard']} "
                    f"sender_link={len(expected_entities) > 1 and expected_entities[1] in (message.get('caption_entities') or [])} "
                    f"reference_code={expected_entities[0] in (message.get('caption_entities') or [])} "
                    f"standalone={'forward_origin' not in message and 'reply_to_message' not in message}",
                    flush=True,
                )
                print(
                    f"group_delivery inspection={item.id} source={photo.telegram_message_id} "
                    f"method={method} message={mid} accepted_ms={accepted_ms}",
                    flush=True,
                )
                row.error = None
                row.attempts = 0
                row.flagged = mid
                row.flagged_ms = accepted_ms
                row.due = None
                return
            delay = body.get("parameters", {}).get("retry_after", 0)
        except OSError:
            code = "annotation failed"
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        row.error = f"{method} {code or 'network error'}"
        row.attempts += 1
        row.due = (
            None
            if row.attempts >= 6 or code in (400, 401, 403, 404)
            else now() + max(delay, 2**row.attempts)
        )
        logging.warning("Group %s failed for inspection %s", row.error, item.id)
