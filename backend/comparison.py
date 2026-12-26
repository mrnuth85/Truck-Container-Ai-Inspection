"""Conservative, provisional comparison. Only a person can confirm repair."""

import re


def valid_container(number):
    value = re.sub(r"[ -]", "", number.upper())
    if not re.fullmatch(r"[A-Z]{3}[UJZ][0-9]{7}", value):
        return False

    def weight(c):
        if c.isdigit():
            return int(c)
        raw = ord(c) - 55
        return raw + (raw - 1) // 10

    return sum(weight(c) * (2**i) for i, c in enumerate(value[:10])) % 11 % 10 == int(
        value[10]
    )


def compare(current, previous):
    def key(d):
        return (
            d["component_code"],
            d["damage_type"].strip().lower(),
            d.get("side", "UNKNOWN").upper(),
        )

    def overlap(a, b):
        if not a or not b:
            return 0
        x, y, w, h = a
        u, v, s, t = b
        both = max(0, min(x + w, u + s) - max(x, u)) * max(
            0, min(y + h, v + t) - max(y, v)
        )
        return both / (w * h + s * t - both) if both else 0

    def findings(report):
        return [
            (p, d)
            for p in report["photos"]
            if p["result"]
            for d in p["result"]["damages"]
        ]

    old = findings(previous)
    matched = set()
    rows = []
    severity = ["MINOR", "MODERATE", "MAJOR", "CRITICAL"]
    for p, d in findings(current):
        candidates = [
            (i, f)
            for i, (_, f) in enumerate(old)
            if i not in matched and f.get("verified") and key(f) == key(d)
        ]
        verdict = "Unable to compare"
        if len(candidates) == 1:
            i, f = candidates[0]
            if (
                key(d)[2] != "UNKNOWN"
                and overlap(f.get("bounding_box"), d.get("bounding_box")) >= 0.45
            ):
                verdict = "Possible existing damage"
                if (
                    d["severity"] in severity
                    and f["severity"] in severity
                    and severity.index(d["severity"]) > severity.index(f["severity"])
                ):
                    verdict = "Potentially worsened"
                matched.add(i)
        elif (
            not candidates
            and previous["checklist"].get(d["component_code"]) == "VISIBLE"
        ):
            verdict = "Newly observed"
        rows.append(
            dict(
                component=d["component_code"],
                damage=d["damage_type"],
                photo=p["id"],
                assessment=verdict,
            )
        )
    for i, (p, d) in enumerate(old):
        if i not in matched:
            rows.append(
                dict(
                    component=d["component_code"],
                    damage=d["damage_type"],
                    assessment="Prior observation without confirmed match",
                )
            )
    return rows
