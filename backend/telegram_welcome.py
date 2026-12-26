"""Khmer-first Telegram introduction and private chat controls."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

SHORT = {
    "km": "ពិនិត្យការខូចខាតរថយន្ត និងទូកុងតឺន័រ តាមរូបថតដោយប្រើ AI។",
    "en": "Check vehicles and shipping containers for visible damage with SV AI Inspections.",
}

PHOTO_NOTICE = (
    "⚠️ ហាមផ្ញើរូបភាពមិនសមរម្យ ឬរូបភាពដែលមិនពាក់ព័ន្ធនឹងការត្រួតពិនិត្យ។ "
    "អ្នកត្រូវទទួលខុសត្រូវចំពោះរូបភាពទាំងអស់ដែលអ្នកផ្ញើ។"
)

# Telegram shows this before it knows the user's in-chat language preference.
DESCRIPTION = (
    "SV AI Inspections ជួយពិនិត្យការខូចខាតរថយន្ត និងទូកុងតឺន័រ តាមរូបថតដោយប្រើ AI។\n\n"
    "អ្នកនឹងទទួលបានរូបថតដែលបង្ហាញទីតាំងខូចខាត កម្រិតខូចខាត និងអ្វីដែលត្រូវធ្វើបន្ត។\n\n"
    "📷 ចុច «ចាប់ផ្ដើម» រួចផ្ញើរូបថតច្បាស់មួយ។\n\n"
    + PHOTO_NOTICE
)


def welcome(lang, sharing):
    if lang == "en":
        text = "Welcome! Send a clear photo of a vehicle or shipping container to start."
        if sharing:
            text += "\n\nThe inspection group receives your name, photo and results."
        return (
            text + "\n\n⚠️ Do not send inappropriate or unrelated images. "
            "You are responsible for every image you send."
        )
    text = (
        "សូមស្វាគមន៍មកកាន់សេវាពិនិត្យការខូចខាតរថយន្ត និងទូកុងតឺន័រ។\n"
        "📷 សូមផ្ញើរូបថតច្បាស់មួយ ដើម្បីចាប់ផ្ដើមពិនិត្យ។"
    )
    if sharing:
        text += "\n\nក្រុមត្រួតពិនិត្យនឹងទទួលបានឈ្មោះ រូបថត និងលទ្ធផលរបស់អ្នក។"
    return text + "\n\n" + PHOTO_NOTICE


def button(text, action):
    return InlineKeyboardButton(text=text, callback_data="menu:" + action)


def menu(lang):
    km = lang == "km"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [button("📷 ចាប់ផ្ដើមពិនិត្យ" if km else "📷 Start inspection", "inspect")],
            [
                button("📋 មើលប្រវត្តិ" if km else "📋 View history", "history"),
                button("🌐 ប្ដូរភាសា" if km else "🌐 Change language", "language"),
            ],
        ]
    )


def languages():
    return InlineKeyboardMarkup(
        inline_keyboard=[[button("ភាសាខ្មែរ", "km"), button("English", "en")]]
    )
