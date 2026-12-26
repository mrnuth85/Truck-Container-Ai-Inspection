"""Score supervisor-reviewed container findings locally using the audit JSONL export."""

import json
import sys
from collections import Counter


def overlap(a, b):
    x, y, w, h = a
    u, v, s, t = b
    area = max(0, min(x + w, u + s) - max(x, u)) * max(0, min(y + h, v + t) - max(y, v))
    return area / (w * h + s * t - area) if area else 0


def score(rows):
    # Compare original predictions to the last corrections for the same photo.
    photos = {}
    for row in rows:
        entry = photos.setdefault(row["photo"], [row["sha256"], row["before"], None])
        entry[2] = row["after"]
    totals = Counter()
    seen = set()
    for sha, predicted, reviewed in photos.values():
        if sha in seen or not any(
            d["component_code"].startswith("CONTAINER_") for d in predicted + reviewed
        ):
            continue
        seen.add(sha)
        totals["photos"] += 1
        boxes = [d for d in predicted if d.get("bounding_box")]
        targets = [d for d in reviewed if d.get("bounding_box")]
        totals["unlocated_predictions"] += len(predicted) - len(boxes)
        totals["unlocated_reviews"] += len(reviewed) - len(targets)
        totals["predicted"] += len(boxes)
        totals["reviewed"] += len(targets)
        totals["unknown"] += sum(d["component_code"] == "UNKNOWN" for d in predicted)
        pairs = sorted(
            (overlap(a["bounding_box"], b["bounding_box"]), i, j)
            for i, a in enumerate(boxes)
            for j, b in enumerate(targets)
        )
        used, matched = set(), set()
        for iou, i, j in reversed(pairs):
            if iou < 0.5 or i in used or j in matched:
                continue
            used.add(i)
            matched.add(j)
            totals["located"] += 1
            a, b = boxes[i], targets[j]
            if a["component_code"] == b["component_code"] != "UNKNOWN":
                totals["correct_part"] += 1
            for field in ("severity", "side"):
                if a.get(field) != b.get(field):
                    totals[field + "_disagreements"] += 1
    return dict(
        totals,
        box_recall=totals["located"] / totals["reviewed"]
        if totals["reviewed"]
        else None,
        part_precision=totals["correct_part"] / totals["predicted"]
        if totals["predicted"]
        else None,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            score(json.loads(line) for line in sys.stdin if line.strip()), indent=2
        )
    )
