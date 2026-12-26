"""Render a private reply without changing the stored evidence."""

from functools import lru_cache
from datetime import datetime, timedelta, timezone
import io
import json
import re
import threading
import time

import httpx
from PIL import Image, ImageDraw, ImageOps, features

from db import storage, container_parts
from driver_advice import advice
from pdf_export import font

# Severity order also controls which findings appear first in a short caption.
LEVELS = {
    "CRITICAL": ("បន្ទាន់", "#a60c39"),
    "MAJOR": ("ធ្ងន់ធ្ងរ", "#d33721"),
    "MODERATE": ("មធ្យម", "#b15900"),
    "MINOR": ("ស្រាល", "#007765"),
    "UNKNOWN": ("មិនច្បាស់", "#4a5b75"),
}


ICONS = {
    "CRITICAL": "🛑",
    "MAJOR": "🔶",
    "MODERATE": "🟡",
    "MINOR": "🔵",
    "UNKNOWN": "◻️",
}


def number(value, km):
    return (
        str(value).translate(str.maketrans("0123456789", "០១២៣៤៥៦៧៨៩"))
        if km
        else str(value)
    )


def short(value, limit):
    text = " ".join((value or "").split())
    text = re.sub(r"(?i)https?://\S+|www\.\S+|@\w+", "", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…"


def localized(value, khmer):
    return value and (not khmer or re.search("[ក-៿]", value))


def findings(photo):
    return sorted(
        (photo.result or {}).get("damages", []),
        key=lambda d: list(LEVELS).index(d["severity"]),
    )


# Older inspections stored English labels. Keep their full notes available.
LEGACY_LABELS = {
    "Bent and distorted upper rail": "របារខាងលើកោង និងខូចទ្រង់ទ្រាយ",
    "Buckling and lower-edge deformation": "ប៉ោង និងខូចទ្រង់ទ្រាយគែមខាងក្រោម",
    "Buckling and lower-edge separation": "ប៉ោង និងរបើកគែមខាងក្រោម",
    "Extensive abrasion and paint loss": "កកិត និងរបកថ្នាំយ៉ាងច្រើន",
    "Extensive side panel buckling and denting": "បន្ទះចំហៀងប៉ោង និងកំពិតយ៉ាងខ្លាំង",
    "Heavy corrosion and lower-end deterioration": "ច្រេះខ្លាំង និងខូចផ្នែកខាងក្រោម",
    "Large side panel rupture": "បន្ទះចំហៀងរហែកធំ",
    "Secondary side panel puncture": "បន្ទះចំហៀងធ្លុះមួយកន្លែងទៀត",
    "Severe bending and displacement": "កោងខ្លាំង និងរបូតពីទីតាំងដើម",
    "Severe buckling and deformation": "ប៉ោងខ្លាំង និងខូចទ្រង់ទ្រាយ",
    "Surface corrosion": "ច្រេះលើផ្ទៃ",
}


def part_label(finding, km=True):
    part = container_parts.get(finding.get("component_code"))
    if not part:
        return ""
    name = part["km" if km else "en"]
    if part["side"] == "UNKNOWN":
        side = finding.get("side")
        if side in ("LEFT", "RIGHT"):
            name += " " + (
                {"LEFT": "ឆ្វេង", "RIGHT": "ស្តាំ"}[side] if km else side.lower()
            )
    return name


def preview_findings(photo, *, authorized=False):
    items = findings(photo)
    rows = []
    for n, d in enumerate(items, 1):
        level, color = LEVELS[d["severity"]]
        label = d.get("damage_type") or ""
        description = d.get("description")
        action = d.get("recommendation")
        original = [
            v for v in (label, description, action) if v and not localized(v, True)
        ]
        if not localized(label, True):
            label = LEGACY_LABELS.get(
                label, description if localized(description, True) else "ចំណុចខូច"
            )
        rows.append(
            dict(
                number=number(n, True),
                level=level,
                icon=ICONS[d["severity"]],
                color=color,
                label=label,
                part=part_label(d),
                located=bool(d.get("bounding_box")),
                box=d.get("bounding_box"),
                description=(
                    description
                    if description != label and localized(description, True)
                    else None
                ),
                action=action if localized(action, True) else None,
                original=list(dict.fromkeys(original)),
            )
        )
    result = photo.result or {}
    extra = result.get("review_candidates", [])
    return dict(
        analyzed=bool(result),
        driver_advice=advice([result], authorized=authorized),
        findings=rows,
        urgent=any(
            d["severity"] == "CRITICAL" or d.get("safety_warning")
            for d in items + extra
        ),
        review=bool(extra or result.get("quality_issues")),
    )


def caption(photo, ref, link="", *, sender=None, submitted_at=None):
    km = photo.telegram_language != "en"
    items = findings(photo)
    # Keep box numbers aligned with the full image and Quick View.
    # Keep safety warnings visible even if lower-severity rows would fill the caption.
    points = sorted(
        enumerate(items, 1),
        key=lambda pair: not (
            pair[1]["severity"] in ("CRITICAL", "MAJOR") or pair[1].get("safety_warning")
        ),
    )
    # Reserve the full driver instruction before fitting individual findings.
    lines = [f"#{ref}" if sender else f"AI · {ref}"]
    if sender:
        label = "អ្នកផ្ញើ" if km else "Sender"
        lines.append(f"👤 {label} · {sender}")
    if sender and submitted_at is not None:
        local = datetime.fromtimestamp(submitted_at, timezone(timedelta(hours=7)))
        lines.append(local.strftime("🕒 %a, %b %d %I:%M %p"))
    lines.extend([advice([photo.result], km), ""])
    if not photo.result:
        lines.append(
            "វិភាគមិនបាន។ សូមផ្ញើរូបច្បាស់ម្ដងទៀត។"
            if km
            else "Analysis failed. Please resend a clear photo."
        )
    elif not items:
        lines.pop()  # The driver assessment already describes the result.
    else:
        for index, (n, d) in enumerate(points):
            level = LEVELS[d["severity"]][0] if km else d["severity"].title()
            label = d.get("damage_type")
            if not localized(label, km):
                label = d.get("description")
            if not localized(label, km):
                label = "ចំណុចខូច" if km else "Damage"
            position = (
                ""
                if d.get("bounding_box")
                else (" · ទីតាំងមិនច្បាស់" if km else " · Location uncertain")
            )
            action = d.get("recommendation")
            if not localized(action, km):
                action = (
                    "សូមឱ្យជាងពិនិត្យផ្ទាល់។" if km else "Have a technician inspect this area."
                )
            part = part_label(d, km)
            prefix = part + " · " if part else ""
            icon = ICONS[d["severity"]]
            warning = " ⚠️" if d.get("safety_warning") else ""
            line = f"{icon} {number(n, km)}. {prefix}{short(label, 40)} · {level}{position}{warning}\n   → {short(action, 80)}"
            if (
                index >= 5
                or len(("\n".join(lines + [line])).encode("utf-16-le")) > 1960
            ):
                remaining = len(points) - index
                lines.append(
                    f"នៅសល់ {number(remaining, km)} ចំណុចទៀត។"
                    if km
                    else f"{remaining} more findings."
                )
                break
            lines.append(line)
    if link and len("\n".join(lines + [link]).encode("utf-16-le")) <= 2048:
        lines.append(link)
    return "\n".join(lines)


def annotated(photo, *, khmer=None, telegram_padding=True):
    with Image.open(storage / photo.id) as original:
        original.thumbnail((1800, 1800))
        image = ImageOps.exif_transpose(original).convert("RGB")
    w, h = image.size
    # Pad unusually long images to Telegram's supported aspect ratio.
    if telegram_padding and max(w, h) > 15 * min(w, h):
        image = ImageOps.pad(
            image, (max(w, h // 15 + 1), max(h, w // 15 + 1)), color="#17232c"
        )
    dx, dy = (image.width - w) // 2, (image.height - h) // 2
    draw = ImageDraw.Draw(image)
    size = max(14, round(max(w, h) / 38))
    width = max(3, size // 6)
    km = photo.telegram_language != "en" if khmer is None else khmer
    labels = []
    for n, d in enumerate(findings(photo), 1):
        if not d.get("bounding_box"):
            continue
        x, y, bw, bh = d["bounding_box"]
        left, top = dx + round(x * w), dy + round(y * h)
        right, bottom = dx + round((x + bw) * w), dy + round((y + bh) * h)
        level, color = LEVELS[d["severity"]]
        draw.rectangle((left, top, right, bottom), outline=color, width=width)
        text = f"{number(n, km)}  {level if km else d['severity'].title()}"
        if km and not features.check("raqm"):
            text = str(n)
        face = font(size, km and len(text) > 2)
        x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=face)
        tw, th = x1 - x0 + size, y1 - y0 + size // 2
        positions = [
            (left, top - th),
            (left, bottom),
            (right - tw, top - th),
            (right - tw, bottom),
            (left, top),
            (right - tw, bottom - th),
        ]
        for a, b in positions:
            a, b = max(0, min(a, image.width - tw)), max(0, min(b, image.height - th))
            if all(
                a + tw <= x0_box or b + th <= t or a >= r or b >= bt
                for (x0_box, t, r, bt), *_ in labels
            ):
                break
        labels.append(
            (
                (a, b, a + tw, b + th),
                color,
                text,
                face,
                (a + size // 2 - x0, b + size // 4 - y0),
            )
        )
    # If no box is reliable, keep the entire image and explicitly label the uncertainty.
    if telegram_padding and not labels and findings(photo):
        text = "ទីតាំងមិនច្បាស់" if km and features.check("raqm") else "Location uncertain"
        face = font(size, not text.isascii())
        x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=face)
        panel = Image.new(
            "RGB",
            (max(image.width, x1 - x0 + size), image.height + y1 - y0 + size),
            "#17232c",
        )
        panel.paste(image, ((panel.width - image.width) // 2, 0))
        ImageDraw.Draw(panel).text(
            (size // 2 - x0, image.height + size // 2 - y0),
            text,
            font=face,
            fill="white",
        )
        image = panel
    for rect, color, text, face, point in labels:
        draw.rounded_rectangle(rect, radius=width, fill=color)
        draw.text(point, text, font=face, fill="white")
    buf = io.BytesIO()
    fast = (
        getattr(photo, "model", None) in ("codex/gpt-6.3-astra", "cx/gpt-6.3-astra")
        and km
    )
    image.save(buf, "JPEG", quality=82 if fast else 90, optimize=fast)
    return buf.getvalue()


@lru_cache(maxsize=1)
def telegram_client():
    # HTTPX shares connections between notification threads.
    return httpx.Client(
        trust_env=False,
        limits=httpx.Limits(max_keepalive_connections=2, keepalive_expiry=45),
    )


_warm_lock = threading.Lock()
_warm_until = 0.0


def warm_connection():
    """Overlap DNS and TLS with inference, at most once per burst of photos."""
    global _warm_until
    if not _warm_lock.acquire(blocking=False):
        return
    try:
        if time.monotonic() < _warm_until:
            return
        _warm_until = time.monotonic() + 20
        # The API root redirects. Stay on the Telegram origin and avoid bot calls.
        telegram_client().get(
            "https://api.telegram.org/", follow_redirects=False, timeout=2
        )
    except httpx.HTTPError:
        # Delivery can open its own connection if warm-up fails.
        return
    finally:
        _warm_lock.release()


def reply_context(chat, photo):
    data = {"chat_id": chat}
    if photo.telegram_message_id:
        data["reply_parameters"] = json.dumps(
            {
                "message_id": photo.telegram_message_id,
                "allow_sending_without_reply": True,
            }
        )
    return data


def deliver(token, chat, photo, ref, link=""):
    from telegram_screening import WARNINGS, NEXT_STEP
    warning = WARNINGS.get(getattr(photo, "error", None))
    invalid_json = getattr(photo, "error", None) in ("Invalid model JSON", "Duplicate JSON keys")
    data = reply_context(chat, photo)
    if not warning and (markup := getattr(photo, "reply_markup", None)):
        data["reply_markup"] = json.dumps(markup, ensure_ascii=False)
    if invalid_json:
        text = (f"⚠️ {ref} · AI returned an unreadable result. Please try again later."
                if photo.telegram_language == "en" else
                f"⚠️ {ref} · មិនអាចអានលទ្ធផលពីសេវា AI បានទេ។ សូមសាកល្បងម្ដងទៀតនៅពេលក្រោយ។")
    else:
        text = warning + NEXT_STEP if warning else caption(photo, ref, link)
    try:
        jpeg = annotated(photo) if photo.result and not warning else None
    except OSError:
        jpeg = None
    method = "sendPhoto" if jpeg else "sendMessage"
    data["caption" if jpeg else "text"] = text
    files = {"photo": ("inspection.jpg", jpeg, "image/jpeg")} if jpeg else None
    try:
        response = telegram_client().post(
            f"https://api.telegram.org/bot{token}/{method}",
            data=data,
            files=files,
            timeout=25,
        )
        return (
            method
            if response.is_success and response.json().get("ok") is True
            else None
        )
    except (httpx.HTTPError, ValueError):
        # Telegram includes the secret in the request URL. Never log that URL.
        return False


def delete_confirmation(token, receipt):
    if token.partition(":")[0] != str(receipt.bot_id):
        return False
    try:
        response = telegram_client().post(
            f"https://api.telegram.org/bot{token}/deleteMessage",
            data={"chat_id": str(receipt.chat_id), "message_id": receipt.message_id},
            timeout=5,
        )
        data = response.json()
        return data.get("ok") is True or (
            response.status_code == 400
            and "message to delete not found" in data.get("description", "").lower()
        )
    except (httpx.HTTPError, ValueError):
        return False


def show_retry_time(token, receipt, ref, due):
    """Update only the original private receipt, never post a second message."""
    if receipt.delivered or str(receipt.bot_id) != token.partition(":")[0]:
        return False
    local = datetime.fromtimestamp(due, timezone(timedelta(hours=7)))
    text = (
        f"✅ បានទទួលរូបថតហើយ · {ref}\n"
        "⏳ សេវា AI បានកំណត់ចំនួនសំណើជាបណ្ដោះអាសន្ន។\n"
        f"🔄 ប្រព័ន្ធនឹងសាកល្បងម្ដងទៀតដោយស្វ័យប្រវត្តិ ក្រោយម៉ោង {local:%H:%M} "
        f"ថ្ងៃទី {local:%d/%m/%Y} (ម៉ោងកម្ពុជា)។\n"
        "សូមរង់ចាំ។ មិនចាំបាច់ផ្ញើរូបថតម្ដងទៀតទេ។"
    )
    try:
        response = telegram_client().post(
            f"https://api.telegram.org/bot{token}/editMessageText",
            data=dict(chat_id=receipt.chat_id, message_id=receipt.message_id, text=text),
            timeout=6,
        )
        body = response.json()
        if response.status_code == 400 and "message is not modified" in body.get("description", "").lower():
            return True
        message = body.get("result") or {}
        return (body.get("ok") is True and message.get("message_id") == receipt.message_id
                and message.get("chat", {}).get("id") == receipt.chat_id
                and message.get("text") == text)
    except (httpx.HTTPError, ValueError, AttributeError):
        return False
