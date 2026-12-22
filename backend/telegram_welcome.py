"""Khmer-first Telegram introduction and private chat controls."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

SHORT = {
    "km": "ពិនិត្យការខូចខាតកុងតឺន័រ និងរថយន្តតាមរូបថត ដោយប្រើ AI។",
    "en": "Check container and vehicle photos for visible damage with SV AI Inspections.",
}

# Telegram shows this before it knows the user's in-chat language preference.
DESCRIPTION = (
    "SV AI Inspections ជួយពិនិត្យការខូចខាតកុងតឺន័រ និងរថយន្តតាមរូបថត។\n\n"
    "អ្នកនឹងទទួលបានរូបថតដែលបង្ហាញទីតាំងខូចខាត កម្រិតធ្ងន់ធ្ងរ និងការណែនាំសម្រាប់អ្នកបើកបរ។\n\n"
    "📷 ចុច «ចាប់ផ្ដើម» រួចផ្ញើរូបថតច្បាស់មួយ។"
)


def welcome(lang, sharing):
    if lang == "en":
        text = "Welcome! Send a clear photo of a container or vehicle to start."
        if sharing:
            text += "\n\nThe inspection group receives your name, photo and results."
    else:
        text = "សូមស្វាគមន៍! ផ្ញើរូបថតកុងតឺន័រ ឬរថយន្តឱ្យច្បាស់ ដើម្បីចាប់ផ្ដើមពិនិត្យ។"
        if sharing:
            text += "\n\nក្រុមត្រួតពិនិត្យនឹងទទួលបានឈ្មោះ រូបថត និងលទ្ធផលរបស់អ្នក។"
    return text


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
