"""Read provider model IDs without exposing credentials or invoking inference."""
import asyncio
import json
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field

from db import cipher
from vision import Adapter, Mode, check_url


class CatalogRequest(BaseModel):
    endpoint: str = Field(min_length=1, max_length=512)
    adapter: Adapter
    key: str = Field(default="", max_length=4096)


class ModelTest(CatalogRequest):
    model: str = Field(min_length=1, max_length=150)
    mode: Mode = "FAST"
    mapping: dict[str, str] = {}


def supports_images(row):
    architecture = row.get("architecture")
    inputs = row.get("input_modalities")
    if inputs is None and isinstance(architecture, dict):
        inputs = architecture.get("input_modalities")
    if isinstance(inputs, list) and inputs:
        return "image" in inputs
    caps = row.get("capabilities")
    if isinstance(caps, dict):
        return caps.get("vision") is True
    return isinstance(caps, list) and "vision" in caps


def catalog_key(data, provider):
    if not data.key and provider and provider.secret:
        if provider.endpoint != data.endpoint or provider.adapter != data.adapter:
            raise HTTPException(422, "Re-enter the key after changing the endpoint or adapter.")
        return cipher().decrypt(provider.secret.encode()).decode()
    return data.key


async def load_models(data, provider=None):
    try:
        check_url(data.endpoint, data.adapter)
        url = urlsplit(data.endpoint)
        _ = url.port
    except ValueError as exc:
        raise HTTPException(422, "Enter an approved vision endpoint.") from exc
    path = url.path.rstrip("/")
    if data.adapter == "Ollama" and path.endswith(("/api/generate", "/api/chat")):
        path = path.rsplit("/", 1)[0] + "/tags"
    elif data.adapter in ("OpenAI", "OpenRouter", "Compatible") and path.endswith("/chat/completions"):
        path = path.removesuffix("/chat/completions") + "/models"
    else:
        raise HTTPException(422, "Model discovery is unavailable for this endpoint. Enter the model ID manually.")
    key = catalog_key(data, provider)
    headers = {"Authorization": "Bearer " + key} if key else {}
    try:
        async with asyncio.timeout(30), httpx.AsyncClient(trust_env=False, timeout=25, follow_redirects=False) as client:
            async with client.stream("GET", url._replace(path=path).geturl(), headers=headers) as response:
                if response.status_code in (401, 403):
                    raise HTTPException(422, "The provider rejected catalog access. Check the API key.")
                if response.status_code == 429:
                    raise HTTPException(503, "The provider is rate limiting model lists. Try again later.")
                response.raise_for_status()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 8_000_000:
                        raise HTTPException(502, "The model list is too large. Enter the ID manually.")
        body = json.loads(raw)
    except (TimeoutError, httpx.HTTPError, ValueError):
        raise HTTPException(502, "Could not load models. Check the endpoint or enter the ID manually.") from None
    ollama = data.adapter == "Ollama"
    rows = body.get("models" if ollama else "data") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise HTTPException(502, "Unexpected model list format. Enter the ID manually.")
    ids, vision = set(), set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        value = row.get("name" if ollama else "id")
        if isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= 150:
            ids.add(value.strip())
            if supports_images(row):
                vision.add(value.strip())
    return {"models": sorted(ids, key=str.casefold), "vision": sorted(vision, key=str.casefold)}
