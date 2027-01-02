from telegram_screening import WARNINGS
from typing import Annotated, Literal
from pydantic import BaseModel, Field
from statistics import mean
from db import Attempt, Policy, Provider, now, env


PhotoCount = Annotated[int, Field(strict=True, ge=1, le=50)]


class UploadLimit(BaseModel):
    upload_limit: PhotoCount


class VideoLimits(BaseModel):
    video_frame_limit: PhotoCount
    video_send_limit: int = Field(strict=True, ge=1, le=10)  # one Telegram album


class Settings(BaseModel):
    upload_limit: PhotoCount = 12
    video_frame_limit: PhotoCount = 10
    video_send_limit: int = Field(default=10, ge=1, le=10)
    strategy: Literal["priority", "fastest", "cost", "quality"] = "priority"
    default_mode: Literal["FAST", "STANDARD", "ADVANCED"] = "FAST"
    fallback: bool = False
    concurrency: int = Field(default=4, ge=1, le=8)
    timeout: int = Field(default=45, ge=5, le=120)
    retries: int = Field(default=2, ge=0, le=3)
    share_minutes: int = Field(default=30, ge=1, le=1440)


def settings(db):
    row = db.get(Policy, 1)
    if row:
        return Settings(**row.settings)
    return Settings(
        strategy=env.get("AI_ROUTING_STRATEGY", "priority"),
        default_mode=env.get("AI_DEFAULT_MODE", "FAST"),
        concurrency=env.get("AI_MAX_CONCURRENT_REQUESTS", 4),
        timeout=env.get("AI_REQUEST_TIMEOUT_SECONDS", 45),
        retries=env.get("AI_MAX_RETRIES", 2),
        share_minutes=env.get("REPORT_SHARE_EXPIRATION_MINUTES", 30),
    )


def route(db, mode, policy):
    choices = []
    throttled = []
    for p in (
        db.query(Provider)
        .filter_by(enabled=True)
        .order_by(Provider.priority, Provider.id)
    ):
        if mode not in p.modes:
            continue
        attempts = (
            db.query(Attempt)
            .filter(
                Attempt.provider == p.name,
                Attempt.model == p.model,
                Attempt.outcome.notin_(["cached", *WARNINGS]),
            )
            .order_by(Attempt.id.desc())
            .limit(50)
            .all()
        )
        circuit_open = (
            len(attempts) >= 3
            and attempts[0].created > now() - 120
            and all(a.outcome != "ok" for a in attempts[:3])
        )
        if circuit_open and not any(a.outcome in ("HTTP 429", "RateLimit") for a in attempts[:3]):
            continue
        times = [a.duration_ms for a in attempts if a.outcome == "ok"]
        score = {
            "priority": p.priority,
            "cost": (
                p.estimated_micros if p.estimated_micros is not None else float("inf")
            ),
            "quality": -p.quality,
            "fastest": mean(times) if times else float("inf"),
        }[policy.strategy]
        (throttled if circuit_open else choices).append((score, p))
    # Prefer healthy routes, but let the worker wait out a shared cooldown
    # instead of treating the only configured model as unavailable.
    if not choices:
        choices = throttled
    ordered = [p for _, p in sorted(choices, key=lambda v: v[0])]
    return ordered if policy.fallback else ordered[:1]
