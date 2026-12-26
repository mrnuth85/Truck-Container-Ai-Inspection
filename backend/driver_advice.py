"""Conservative driver instructions derived from validated findings, never a release."""

from db import Event, container_parts


def cleared(db, item):
    # Approval of a report alone does not authorize use.
    return (
        item.status == "APPROVED"
        and db.query(Event.id)
        .filter_by(inspection=item.id, action="Driver use cleared")
        .first()
        is not None
    )


def can_clear(results):
    return bool(results) and all(
        r
        and r.get("vehicle_type") == "CONTAINER"
        and not r.get("quality_issues")
        and not r.get("review_candidates")
        and all(
            d.get("verified")
            and d.get("severity") in ("MINOR", "MODERATE")
            and not d.get("safety_warning")
            for d in r["damages"]
        )
        and not any(c.get("status") == "UNCERTAIN" for c in r.get("components", []))
        for r in results
    )


def advice(results, km=True, *, authorized=False):
    def tr(en, kh):
        return kh if km else en

    observations = [
        d
        for result in results
        if result
        for d in result.get("damages", []) + result.get("review_candidates", [])
    ]
    urgent = next(
        (
            d
            for d in observations
            if d.get("severity") in ("MAJOR", "CRITICAL") or d.get("safety_warning")
        ),
        None,
    )
    if urgent:
        detail = tr(
            "Major damage or a safety concern was flagged.",
            "រកឃើញសញ្ញាខូចខាតធ្ងន់ ឬហានិភ័យសុវត្ថិភាព។",
        )
        part = container_parts.get(urgent.get("component_code"))
        if part:
            detail += "\n" + tr("Check ", "ផ្នែកត្រូវពិនិត្យ៖ ") + part["km" if km else "en"]
        return (
            tr("🔴 DO NOT USE", "🔴 ហាមប្រើប្រាស់")
            + "\n"
            + detail
            + "\n"
            + tr(
                "Do not load or move it. Notify dispatch immediately and wait for an authorized inspector to clear it.",
                "កុំផ្ទុកទំនិញ ឬផ្លាស់ទី។ សូមជូនដំណឹងដល់អ្នកទទួលខុសត្រូវជាបន្ទាន់ ហើយរង់ចាំការអនុញ្ញាតពីអ្នកត្រួតពិនិត្យ។",
            )
        )
    unclear = not results or any(
        not r
        or r.get("vehicle_type") in (None, "UNKNOWN")
        or r.get("quality_issues")
        or not isinstance(r.get("damages"), list)
        for r in results
    )
    if unclear:
        return tr(
            "🟠 HOLD — insufficient evidence. Do not use it yet. Send clearer photos and request an in-person inspection.",
            "🟠 មិនទាន់អាចប្រើបានទេ។ ភស្តុតាងមិនគ្រប់គ្រាន់។ សូមផ្ញើរូបថតច្បាស់បន្ថែម ហើយស្នើឱ្យអ្នកត្រួតពិនិត្យមកពិនិត្យផ្ទាល់។",
        )
    if authorized and can_clear(results):
        return tr(
            "✅ Inspector cleared this container for driver use.",
            "✅ អ្នកត្រួតពិនិត្យបានអនុញ្ញាតឱ្យអ្នកបើកបរប្រើប្រាស់កុងតឺន័រនេះ។",
        )
    if observations or any(
        c.get("status") in ("DAMAGE_DETECTED", "UNCERTAIN")
        for r in results
        for c in r.get("components", [])
    ):
        return tr(
            "🟠 HOLD — possible damage. Do not load or move it until an authorized inspector checks it in person and clears it.",
            "🟠 ផ្អាកការប្រើប្រាស់។ មានសញ្ញាខូចខាត។ កុំផ្ទុកទំនិញ ឬផ្លាស់ទី រហូតដល់អ្នកត្រួតពិនិត្យពិនិត្យផ្ទាល់ និងអនុញ្ញាតឱ្យប្រើប្រាស់។",
        )
    return tr(
        "✅ No clear damage visible in this photo. This is not clearance. Use only after an authorized inspector checks it in person and approves.",
        "✅ មិនឃើញការខូចខាតច្បាស់ក្នុងរូបនេះទេ។ លទ្ធផលនេះមិនមែនជាការអនុញ្ញាតទេ។ អាចប្រើបានតែបន្ទាប់ពីអ្នកត្រួតពិនិត្យពិនិត្យផ្ទាល់ និងអនុញ្ញាត។",
    )
