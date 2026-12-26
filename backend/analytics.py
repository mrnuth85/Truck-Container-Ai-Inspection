"""Fleet reports computed from authorized inspection records."""

import io
import csv
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
from openpyxl import Workbook
from fastapi.responses import Response
from db import Vehicle, Inspection, Photo, Repair
from workflow import scope

zone = ZoneInfo("Asia/Phnom_Penh")


def aggregate(db, user, start, end, kind, department):
    q = (
        scope(db, user)
        .outerjoin(Vehicle, Inspection.vehicle == Vehicle.id)
        .outerjoin(Repair, Inspection.id == Repair.inspection)
    )
    if start:
        q = q.filter(
            Inspection.created
            >= int(
                datetime.combine(start, datetime.min.time(), tzinfo=zone).timestamp()
            )
        )
    if end:
        q = q.filter(
            Inspection.created
            <= int(datetime.combine(end, datetime.max.time(), tzinfo=zone).timestamp())
        )
    if kind:
        q = q.filter(Vehicle.kind == kind)
    if department:
        q = q.filter(Inspection.department == department)
    records = {}
    stats = {
        key: Counter()
        for key in (
            "daily",
            "monthly",
            "severity",
            "components",
            "vehicles",
            "statuses",
            "repair_cost",
        )
    }
    for item, v, r in q.with_entities(Inspection, Vehicle, Repair).yield_per(200):
        day = datetime.fromtimestamp(item.created, zone).date().isoformat()
        records[item.id] = dict(
            reference=item.ref(),
            date=day,
            kind=v.kind if v else "UNKNOWN",
            vehicle=v.number if v else "",
            status=item.status,
            department=item.department,
            mode=item.mode,
            analyzed_images=0,
            failed_images=0,
            observations=0,
            verified=0,
            critical=0,
            technician=r.technician if r else "",
            currency=r.currency if r else "",
            actual_cost=r.cost_cents / 100 if r and r.cost_cents is not None else None,
        )
        stats["daily"][day] += 1
        stats["monthly"][day[:7]] += 1
        stats["statuses"][item.status] += 1
        if r and r.cost_cents is not None:
            stats["repair_cost"][r.currency] += r.cost_cents / 100
    for p in (
        db.query(Photo)
        .filter(Photo.inspection.in_(q.with_entities(Inspection.id)))
        .yield_per(100)
    ):
        record = records[p.inspection]
        if p.error:
            record["failed_images"] += 1
        if not p.result:
            continue
        record["analyzed_images"] += 1
        for d in p.result["damages"]:
            record["observations"] += 1
            record["critical"] += int(d["severity"] == "CRITICAL")
            record["verified"] += int(bool(d.get("verified")))
            stats["components"][d["component_code"]] += 1
            stats["severity"][d["severity"]] += 1
            if record["vehicle"]:
                stats["vehicles"][record["vehicle"]] += 1
    return list(records.values()), stats


def export_report(rows, stats, format):
    def safe(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    values = [list(rows[0])] if rows else [["reference"]]
    values.extend([safe(v) for v in row.values()] for row in rows)
    if format == "xlsx":
        book = Workbook()
        book.active.title = "Inspections"
        for row in values:
            book.active.append(row)
        for name, counts in stats.items():
            sheet = book.create_sheet(name)
            sheet.append([name, "value"])
            for k, v in counts.items():
                sheet.append([safe(k), v])
        buf = io.BytesIO()
        book.save(buf)
        content = buf.getvalue()
    else:
        buf = io.StringIO()
        csv.writer(buf).writerows(values)
        content = buf.getvalue().encode("utf-8-sig")
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="fleet-report.{format}"'
        },
    )
