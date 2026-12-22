"""Revocable read-only Telegram inspection links, distinct from report shares."""

import json
import re

import httpx
from urllib.parse import urlsplit
from ipaddress import ip_address

from cryptography.fernet import InvalidToken
from fastapi import HTTPException

from db import Inspection, Share, cipher, digest, env, now
from routing import settings


def base_url():
    base = (
        env.get("TELEGRAM_QUICK_VIEW_URL") or env.get("TELEGRAM_PUBLIC_BASE_URL") or ""
    ).rstrip("/")
    if base == "quick-tunnel":
        # The connector receives a different public hostname on each start.
        try:
            with httpx.Client(trust_env=False, timeout=2) as client:
                origin = "http://viewer-tunnel:20241"
                client.get(origin + "/ready").raise_for_status()
                host = (
                    client.get(origin + "/quicktunnel")
                    .raise_for_status()
                    .json()["hostname"]
                )
                if isinstance(host, str) and re.fullmatch(
                    r"[a-z0-9-]+\.trycloudflare\.com", host
                ):
                    return "https://" + host
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        return ""
    try:
        url = urlsplit(base)
        if (
            not url.hostname
            or url.username
            or url.password
            or url.path
            or url.query
            or url.fragment
        ):
            return ""
        if url.scheme == "https":
            return base
        if url.scheme == "http" and env.get("TELEGRAM_QUICK_VIEW_URL"):
            host = ip_address(url.hostname)
            # Public HTTP requires explicitly approving the exact IPv4 origin.
            if (host.version == 4 and host.is_global and not host.is_multicast
                    and url.port and base == f"http://{host}:{url.port}"
                    and base == env.get("TELEGRAM_QUICK_VIEW_HTTP_ORIGIN")):
                return base
            if (
                host.version == 4
                and host.is_private
                and not host.is_loopback
                and not host.is_unspecified
            ):
                return base
    except ValueError:
        pass
    return ""


def button(db, item, photo):
    base = base_url()
    if not base:
        return None
    value = json.dumps(["quick-v1", item.id, item.run, photo.id]).encode()
    token = cipher().encrypt(value).decode()
    db.add(
        Share(
            id=digest(token),
            inspection=item.id,
            expires=now() + 60 * settings(db).share_minutes,
        )
    )
    return {
        "inline_keyboard": [
            [
                {
                    "text": "🔎 មើលលទ្ធផលពេញ · Quick View",
                    "url": base + "/view#view=" + token,
                }
            ]
        ]
    }


def resolve(db, token):
    denied = HTTPException(404, "Inspection link invalid, expired or revoked")
    if not token or len(token) > 512 or not token.isascii():
        raise denied
    grant = db.get(Share, digest(token))
    if not grant or grant.expires <= now():
        raise denied
    try:
        kind, iid, run, selected = json.loads(cipher().decrypt(token.encode()))
    except (InvalidToken, ValueError, TypeError):
        raise denied from None
    item = db.get(Inspection, grant.inspection)
    if kind != "quick-v1" or not item or iid != item.id or run != item.run:
        raise denied
    return item, selected
