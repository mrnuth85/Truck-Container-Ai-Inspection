"""Shared configuration for the API, polling service and notification workers."""

import logging
import os
import re
import httpx
from fastapi import HTTPException
from db import TelegramConfig, cipher, env


CLOUD_API = "https://api.telegram.org"
# Set in docker-compose.yml to use the local Bot API server.
LOCAL_API = os.environ.get("TELEGRAM_API_BASE", "").rstrip("/")
API_BASE = LOCAL_API or CLOUD_API
MAX_VIDEO_BYTES = (100 if LOCAL_API else 20) * 1024**2


def bot_session():
    """aiogram session for the local server; None keeps the default cloud session."""
    if not LOCAL_API:
        return None
    from aiogram.client.session.aiohttp import AiohttpSession
    from aiogram.client.telegram import TelegramAPIServer

    return AiohttpSession(api=TelegramAPIServer.from_base(LOCAL_API, is_local=True))


# HTTPX includes the request URL in its INFO logs. Telegram embeds the token there.
logging.getLogger("httpx").addFilter(
    lambda record: f"{API_BASE}/bot" not in record.getMessage()
)


def configuration(db):
    row = db.get(TelegramConfig, 1)
    if row and env.get("TELEGRAM_MODE") != "webhook":
        return (
            row.enabled,
            cipher().decrypt(row.secret.encode()).decode(),
            row.username,
            row.revision,
        )
    return (
        env.get("TELEGRAM_ENABLED") == "true",
        env.get("TELEGRAM_BOT_TOKEN", ""),
        None,
        "environment",
    )


def verify_bot(token):
    if not re.fullmatch(r"[1-9][0-9]{0,19}:[A-Za-z0-9_-]{20,128}", token):
        raise HTTPException(422, "Enter a valid bot token from BotFather.")
    try:
        with httpx.Client(timeout=6, trust_env=False) as client:

            def fetch(method):
                response = client.post(f"{API_BASE}/bot{token}/{method}")
                if response.status_code in (401, 404):
                    raise HTTPException(
                        422, "Telegram rejected this token. Check BotFather."
                    )
                response.raise_for_status()
                data = response.json()
                if data["ok"] is not True:
                    raise ValueError()
                return data["result"]

            bot = fetch("getMe")
            if not bot["is_bot"] or not re.fullmatch(
                r"[A-Za-z0-9_]{1,64}", bot["username"]
            ):
                raise ValueError()
            if fetch("getWebhookInfo")["url"]:
                raise HTTPException(
                    409,
                    "This bot uses a webhook. Use a dedicated polling bot or remove its webhook first.",
                )
            return bot["username"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(
            502, "Could not verify the bot with Telegram. Check connectivity and retry."
        ) from None
