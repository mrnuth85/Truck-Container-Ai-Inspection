from comparison import valid_container
import io
import zipfile
from openpyxl import Workbook, load_workbook
from fastapi import HTTPException
from db import Vehicle, Assignment, User, now, audit, public
from workflow import require

columns = ["number", "kind", "department", "active"]


def workbook(db):
    book = Workbook()
    sheet = book.active
    sheet.title = "Vehicles"
    sheet.append(columns)
    for v in db.query(Vehicle).order_by(Vehicle.number):
        sheet.append([v.number, v.kind, v.department, v.active])
        for cell in sheet[sheet.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def import_book(db, content, actor):
    require(len(content) <= 4 * 1024**2, "Workbook exceeds 4 MB", 413)
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            require(
                sum(x.file_size for x in z.infolist()) <= 24 * 1024**2,
                "Workbook too large",
                413,
            )
        book = load_workbook(io.BytesIO(content), read_only=True, keep_links=False)
        sheet = book.active
        require(
            sheet.max_column == 4 and sheet.max_row <= 2001,
            "Expected 4 columns and at most 2000 records",
            422,
        )
        rows = sheet.iter_rows(values_only=True)
        require(
            list(next(rows)) == columns,
            "Expected columns number, kind, department, active",
            422,
        )
        seen = set()
        for i, (number, kind, dept, active) in enumerate(rows, 2):
            number = str(number or "").upper().strip()
            dept = str(dept or "").strip()
            require(
                0 < len(number) <= 64
                and not number.startswith("=")
                and not dept.startswith("=")
                and len(dept) <= 80
                and kind in ("CONTAINER", "TRAILER", "TRUCK")
                and isinstance(active, bool),
                f"Invalid vehicle in row {i}",
                422,
            )
            if kind == "CONTAINER":
                require(
                    valid_container(number),
                    f"Invalid ISO 6346 container in row {i}",
                    422,
                )
            require(number not in seen, f"Duplicate vehicle in row {i}", 409)
            seen.add(number)
            db.add(Vehicle(number=number, kind=kind, department=dept, active=active))
        require(seen, "Workbook contains no vehicles", 422)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Unreadable Excel workbook")
    audit(db, actor, "Imported vehicles", note=str(len(seen)))
    db.commit()
    return len(seen)


def assign(db, v_id, driver_id, actor):
    vehicle = db.query(Vehicle).filter_by(id=v_id).with_for_update().first()
    require(vehicle, "Unknown vehicle", 404)
    current = db.query(Assignment).filter_by(vehicle=v_id, ended=None).first()
    if current:
        if driver_id == current.driver:
            return public(current)
        current.ended = now()
    row = None
    if driver_id:
        driver = db.get(User, driver_id)
        require(
            vehicle.active
            and driver
            and driver.active
            and driver.role == "driver"
            and driver.department == vehicle.department,
            "Choose an active driver from the same department",
            422,
        )
        row = Assignment(vehicle=v_id, driver=driver.id, actor=actor.id)
        db.add(row)
    audit(
        db, actor, "Vehicle assignment changed", note=f"{vehicle.number} / {driver_id}"
    )
    db.commit()
    return public(row) if row else {}
