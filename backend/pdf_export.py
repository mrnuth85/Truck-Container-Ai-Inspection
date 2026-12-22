"""Private A4 report. The QR points to an authenticated URL, never a bearer link."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import lru_cache
from pathlib import Path
import cv2
from PIL import Image, ImageDraw, ImageFont, ImageOps
from db import Inspection, Session, Export, User, storage, now, env
from workflow import scope, report


@lru_cache
def font(size, khmer):
    files = (
        [
            "/usr/share/fonts/truetype/noto/NotoSansKhmer-Regular.ttf",
            "/System/Library/Fonts/Supplemental/Khmer Sangam MN.ttf",
        ]
        if khmer
        else [
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for name in files:
        if Path(name).is_file():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default(size)


colors = {
    "MINOR": "#e6b616",
    "MODERATE": "#f28319",
    "MAJOR": "#d93025",
    "CRITICAL": "#870b18",
    "UNKNOWN": "#697583",
}


def pages(data):
    num = 0

    def fresh():
        nonlocal num
        num += 1
        page = Image.new("RGB", (1100, 1556), "white")
        draw = ImageDraw.Draw(page)
        draw.rectangle((0, 0, 1100, 106), "#063e42")
        draw.text(
            (54, 30),
            "SV TRUCKING    /    DAMAGE INSPECTOR",
            font=font(30, False),
            fill="white",
        )
        draw.text((808, 36), data["ref"], font=font(23, False), fill="white")
        draw.line((54, 1445, 1046, 1445), fill="#accac8", width=2)
        draw.text(
            (54, 1465),
            "AI observations require human review. Photos cannot certify roadworthiness.",
            font=font(21, False),
            fill="#435b62",
        )
        draw.text((998, 1465), str(num), font=font(21, False), fill="#435b62")
        return page, draw, 136

    page, draw, y = fresh()

    def line(text, size=24, color="#1a3440", width=980):
        nonlocal page, draw, y
        text = " ".join(str(text).split())
        f = font(size, any("\u1780" <= c <= "\u17ff" for c in text))
        while text:
            n = min(150, len(text))
            while n > 1 and draw.textlength(text[:n], font=f) > width:
                n -= 1
            if n < len(text) and " " in text[:n]:
                n = text.rfind(" ", 0, n)
            if y + size + 20 > 1430:
                yield page
                page, draw, y = fresh()
            draw.text((55, y), text[:n], font=f, fill=color)
            y += size + 19
            text = text[n:].lstrip()

    base = env.get("APP_BASE_URL", "http://localhost:8087").rstrip("/")
    code = cv2.QRCodeEncoder_create().encode(base + "/#inspection=" + str(data["id"]))
    qr = Image.fromarray(code).resize((170, 170), Image.Resampling.NEAREST)
    page.paste(qr, (875, 130))
    yield from line(data["number"] or "Unconfirmed vehicle", 36, width=780)
    yield from line(
        data["kind"] + "    /    " + data["mode"] + "    /    " + data["status"],
        25,
        "#017069",
        780,
    )
    yield from line(
        datetime.fromtimestamp(data["created"], ZoneInfo("Asia/Phnom_Penh")).strftime(
            "%d %b %Y, %H:%M Phnom Penh"
        )
    )
    y = max(y, 308)
    yield from line(data["purpose"])
    yield from line(
        "Assessment  /  " + data["overall"].replace("_", " "),
        27,
        colors.get(data["overall"], "#016860"),
    )
    for event in data["events"]:
        if event["action"] in [
            "APPROVED",
            "REJECTED",
            "REPAIR_VERIFIED",
            "REINSPECTION_REQUIRED",
        ]:
            yield from line(
                f"{event['action']} by user {event['actor']}   {event['note']}"
            )
    for index, p in enumerate(data["photos"], 1):
        if y > 885:
            yield page
            page, draw, y = fresh()
        result = p["result"] or {}
        yield from line(
            f"Evidence {index}   /   {p['provider'] or 'No analysis'}   {p['model'] or ''}",
            25,
            "#00665d",
        )
        with Image.open(storage / p["id"]) as image:
            im = ImageOps.exif_transpose(image).convert("RGB")
            im.thumbnail((978, 430))
            pen = ImageDraw.Draw(im)
            for i, f in enumerate(result.get("damages", []), 1):
                if not f.get("bounding_box"):
                    continue
                x, t, w, h = f["bounding_box"]
                xy = (x * im.width, t * im.height)
                pen.rectangle(
                    (*xy, (x + w) * im.width, (t + h) * im.height),
                    outline=colors[f["severity"]],
                    width=4,
                )
                pen.text(
                    xy,
                    str(i),
                    font=font(20, False),
                    fill="white",
                    stroke_width=2,
                    stroke_fill="black",
                )
            page.paste(im, (55, y))
            y += im.height + 12
        if p["error"]:
            yield from line(p["error"])
        for i, d in enumerate(result.get("damages", []), 1):
            yield from line(
                f"{i}. {d['component_code']}   /   {d['damage_type']}   /   {d['severity']}   /   "
                + ("Verified" if d.get("verified") else "Provisional"),
                22,
                colors[d["severity"]],
            )
            yield from line(
                d["description"]
                + " "
                + d.get("recommendation", "")
                + " "
                + d.get("safety_warning", ""),
                21,
            )
    if data["checklist"]:
        yield from line(
            "Component checklist    /    " + str(data["coverage"]) + "% coverage",
            28,
            "#00665d",
        )
        for component, status in data["checklist"].items():
            yield from line(component + "   /   " + status, 21)
    yield page


def render(data, path):
    sequence = pages(data)
    first = next(sequence)
    first.save(
        path, "PDF", resolution=133, save_all=True, append_images=sequence, quality=88
    )


def generate(key):
    with Session.begin() as db:
        job = db.query(Export).filter_by(id=key).with_for_update().first()
        if not job or job.status != "queued":
            return
        if not db.get(Inspection, job.inspection):
            return
        job.status = "processing"
        job.updated = now()
    tmp = storage / (key + ".partial")
    try:
        with Session() as db:
            owner = db.get(User, job.owner)
            if not owner.active:
                raise PermissionError()
            data = report(db, scope(db, owner).filter_by(id=job.inspection).one())
        render(data, tmp)
        os.replace(tmp, storage / (key + ".pdf"))
        status = "ready"
    except Exception:
        tmp.unlink(missing_ok=True)
        status = "failed"
    with Session.begin() as db:
        job = db.get(Export, key)
        if job:
            job.status = status
            job.updated = now()
    return status
