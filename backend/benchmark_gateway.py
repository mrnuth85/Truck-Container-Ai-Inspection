"""Manual synthetic FAST benchmark. Uses the saved gateway key and may incur charges."""

import argparse
import asyncio
import json
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
from PIL import Image, ImageDraw, ImageOps

from db import Session, Provider
import telegram_results as tg
import vision


def synthetic_scene(variant):
    img = Image.new("RGB", (640, 480), "#b8d4e8")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 360, 640, 480], fill="#888d91")
    d.polygon(
        [(40, 135), (117, 72), (596, 109), (539, 165)],
        fill="#852f25",
        outline="#432a21",
        width=5,
    )
    d.polygon(
        [(539, 165), (596, 109), (596, 343), (539, 418)],
        fill="#6c3128",
        outline="#462c27",
        width=5,
    )
    d.polygon(
        [(40, 135), (539, 165), (539, 418), (40, 391)],
        fill="#b05338",
        outline="#4b211e",
        width=9,
    )
    for x in range(54, 535, 23):
        y = 144 + int((x - 54) * 0.06)
        d.line([(x, y), (x, y + 236)], fill="#8e3c29", width=9)
        d.line([(x + 6, y), (x + 6, y + 236)], fill="#cf694c", width=4)
    for x in [554, 577]:
        d.line([(x, 170), (x, 362)], fill="#ccc6c2", width=6)
    d.polygon(
        [(166, 304), (201, 269), (253, 251), (323, 289), (276, 324), (192, 344)],
        fill="#61241d",
    )
    d.polygon([(166, 304), (203, 297), (253, 251), (201, 269)], fill="#d97453")
    d.polygon([(166, 304), (192, 344), (276, 324), (242, 313)], fill="#421e1c")
    d.line([(424, 206), (401, 242), (416, 262), (388, 295)], fill="#e0c5a3", width=5)
    scene = ImageOps.mirror(img) if variant % 2 else img
    return scene.resize((1200, 900)) if variant >= 2 else scene


async def trial(p, model, variant, limit, mode="FAST"):
    provider = SimpleNamespace(
        **{k: v for k, v in vars(p).items() if not k.startswith("_")}
    )
    provider.model = model
    photo = SimpleNamespace(
        model=model, id="scene.jpg", telegram_language="km", source="telegram"
    )
    row = dict(model=model, variant=variant, mode=mode)
    start = time.perf_counter()
    try:
        image = vision.prepare(photo, mode)
        async with httpx.AsyncClient(
            timeout=limit, trust_env=False, follow_redirects=False
        ) as client:
            r = await asyncio.wait_for(
                vision.request(client, provider, image, mode, language="km"), limit
            )
        row["inference"] = round(time.perf_counter() - start, 3)
        photo.result = r
        jpeg = tg.annotated(photo)
        text = tg.caption(photo, "BENCH")
        boxes = [d["bounding_box"] for d in r["damages"] if d["bounding_box"]]
        khmer = bool(r["damages"]) and all(
            tg.localized(d["recommendation"], True)
            and tg.localized(d["damage_type"], True)
            for d in r["damages"]
        )

        def overlaps(box):
            x, y, w, h = box
            cx = x + w / 2
            if variant % 2:
                cx = 1 - cx
            return (0.20 < cx < 0.57 and 0.44 < y + h / 2 < 0.8) or (
                0.55 < cx < 0.74 and 0.35 < y + h / 2 < 0.68
            )

        row.update(
            vehicle=r["vehicle_type"],
            findings=len(r["damages"]),
            boxes=len(boxes),
            khmer=bool(khmer),
            located=any(map(overlaps, boxes)),
            tokens=r.get("_usage", {}),
            jpeg=len(jpeg),
        )
        row["parts"] = [d["component_code"] for d in r["damages"]]
        row["views"] = r["visible_sides"]
        row["defects"] = [d["damage_type"] for d in r["damages"]]
        row["caption_chars"] = len(text)
        row["locations"] = boxes[:4]
        row["status"] = (
            "valid"
            if khmer
            and row["located"]
            and r["vehicle_type"] == "CONTAINER"
            and jpeg
            and text
            else "quality"
        )
    except Exception as e:
        row["status"] = type(e).__name__
        if isinstance(e, json.JSONDecodeError):
            row["json_failure"] = [e.msg, e.pos, len(e.doc)]
        if isinstance(e, httpx.HTTPStatusError):
            row["http"] = e.response.status_code
        if hasattr(e, "errors"):
            row["fields"] = [v["loc"] for v in e.errors()][:3]
    row["seconds"] = round(time.perf_counter() - start, 3)
    print(json.dumps(row), flush=True)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+")
    parser.add_argument(
        "--variants", type=int, choices=range(4), nargs="+", default=[0]
    )
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--provider", type=int, default=1)
    args = parser.parse_args()
    with Session() as db, tempfile.TemporaryDirectory() as directory:
        p = db.get(Provider, args.provider)
        if not p or not p.enabled or not vision.fast_gateway(p, "FAST"):
            parser.error(
                "Select an enabled provider on the configured compatible gateway"
            )
        root = Path(directory)
        vision.storage = tg.storage = root
        models = args.models
        for variant in args.variants:
            synthetic_scene(variant).save(root / "scene.jpg", "JPEG", quality=90)
            for i in range(0, len(models), 2):
                await asyncio.gather(
                    *(
                        trial(p, model, variant, args.timeout)
                        for model in models[i : i + 2]
                    )
                )


if __name__ == "__main__":
    asyncio.run(main())
