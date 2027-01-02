"""Shared conversation rules for polling and webhook deliveries."""

from db import Session, User, Vehicle
from workflow import MODES, EDITORS

TEXT = {
    "vehicle": (
        "Enter a registered vehicle number or /skip.",
        "បញ្ចូលលេខយានយន្ត ឬ /skip។",
    ),
    "purpose": (
        "What should I check?",
        "តើចង់ឱ្យពិនិត្យអ្វី?",
    ),
    "mode": (
        "Choose FAST, STANDARD or ADVANCED.",
        "ជ្រើសរើស FAST, STANDARD ឬ ADVANCED។",
    ),
    "photo": (
        "Send a photo or an album. For best detail, send original files.",
        "ផ្ញើរូបថត ឬកម្រងរូបថត។ សម្រាប់ព័ត៌មានលម្អិត សូមផ្ញើឯកសារដើម។",
    ),
    "received": (
        "✅ Photo received. Checking for damage…",
        "✅ បានទទួលរូបថតហើយ។ កំពុងពិនិត្យការខូចខាត…",
    ),
    "video": (
        "This video could not be read. Send a video under 100 MB, or clear still photos. Do not use the container until an authorized inspector checks and clears it.",
        "មិនអាចអានវីដេអូនេះបានទេ។ សូមផ្ញើវីដេអូតូចជាង ១០០ MB ឬរូបថតច្បាស់។ កុំប្រើប្រាស់កុងតឺន័ររហូតដល់អ្នកត្រួតពិនិត្យពិនិត្យផ្ទាល់ និងអនុញ្ញាត។",
    ),
    "received_video": (
        "✅ Video received. Checking the clearest frames. Damage not visible in these frames can be missed.",
        "✅ បានទទួលវីដេអូហើយ។ កំពុងពិនិត្យរូបភាពច្បាស់ៗពីវីដេអូ។ ការខូចខាតដែលមើលមិនឃើញក្នុងរូបភាពទាំងនោះ អាចត្រូវបានរំលង។",
    ),
    "video_limit": (
        "You can send up to {limit} videos at a time. The extra videos were not checked, so send them again separately. Do not treat the container as cleared.",
        "អ្នកអាចផ្ញើវីដេអូបានច្រើនបំផុត {limit} ក្នុងមួយដង។ វីដេអូដែលលើសមិនបានពិនិត្យទេ សូមផ្ញើម្តងទៀតដោយឡែក។ កុំចាត់ទុកថាកុងតឺន័រនេះបានអនុញ្ញាតឱ្យប្រើ។",
    ),
    "limit": (
        "Up to {limit} photos, 12 MB each, 60 MB total.",
        "អតិបរមា {limit} រូប។ មួយរូប ១២ MB និងសរុប ៦០ MB។",
    ),
    "invalid": ("Check the photo and try again.", "សូមពិនិត្យរូបថត រួចផ្ញើម្ដងទៀត។"),
    "unknown": (
        "Vehicle unavailable. Try another number or /skip.",
        "រកមិនឃើញយានយន្ត។ សូមសាកលេខផ្សេង ឬ /skip។",
    ),
    "cancel": (
        "Draft cancelled. Existing jobs are unchanged.",
        "បានបោះបង់សេចក្ដីព្រាង។ ការងារដែលបានដាក់ស្នើមិនផ្លាស់ប្តូរទេ។",
    ),
    "empty": ("No inspections yet.", "មិនទាន់មានការត្រួតពិនិត្យ។"),
}


def language(data):
    # Previous versions wrote "en" even when no language was chosen.
    return "en" if data.get("preferred_language") == "en" else "km"


def phrase(name, data):
    return TEXT[name][int(language(data) == "km")]


def status_text(status, data):
    if language(data) == "en":
        return status.replace("_", " ").title()
    return {
        "AI_QUEUED": "កំពុងរង់ចាំ",
        "AI_PROCESSING": "កំពុងវិភាគ",
        "AI_PRELIMINARY_COMPLETED": "កំពុងវិភាគ",
        "AI_COMPLETED": "វិភាគរួច",
        "PARTIAL": "វិភាគបានខ្លះ",
        "FAILED": "វិភាគមិនបាន",
        "CANCELLED": "បានបោះបង់",
        "PENDING_REVIEW": "រង់ចាំពិនិត្យ",
        "UNDER_REVIEW": "កំពុងពិនិត្យ",
        "APPROVED": "បានអនុម័ត",
        "REJECTED": "បានបដិសេធ",
        "REINSPECTION_REQUIRED": "ត្រូវពិនិត្យឡើងវិញ",
        "REPAIR_REQUIRED": "ត្រូវជួសជុល",
        "REPAIR_IN_PROGRESS": "កំពុងជួសជុល",
        "REPAIR_VERIFIED": "បានផ្ទៀងផ្ទាត់",
        "CLOSED": "បានបិទ",
    }.get(status, "បានទទួល")


def advance(data, text, owner):
    text = text.strip()
    if text == "/inspect":
        with Session() as db:
            step = "vehicle" if db.get(User, owner).role in EDITORS else "purpose"
        return {"step": step, "preferred_language": language(data)}, step
    if text == "/cancel":
        return {"preferred_language": language(data)}, "cancel"
    updated = dict(data)
    step = data.get("step")
    if step == "vehicle":
        if text != "/skip":
            with Session() as db:
                user = db.get(User, owner)
                if user.role not in EDITORS:
                    return {
                        "step": "purpose",
                        "preferred_language": language(data),
                    }, "purpose"
                q = db.query(Vehicle).filter_by(active=True, number=text.upper())
                if user.role not in ("admin", "administrator"):
                    q = q.filter_by(department=user.department)
                vehicle = q.first()
                if not vehicle:
                    return data, "unknown"
                updated["vehicle"] = vehicle.id
        updated["step"] = "purpose"
    elif step == "purpose":
        if not 1 <= len(text) <= 180:
            return data, "purpose"
        updated.update(purpose=text, step="mode")
    elif step == "mode":
        if text.upper() not in MODES:
            return data, "mode"
        updated.update(mode=text.upper(), step="photo")
    else:
        return data, "photo"
    return updated, updated["step"]
