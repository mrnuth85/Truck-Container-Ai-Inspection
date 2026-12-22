import os
import time
import json
import hashlib
import secrets
from pathlib import Path
from sqlalchemy import (
    Column,
    Index,
    Integer,
    String,
    JSON,
    ForeignKey,
    Boolean,
    BigInteger,
    create_engine,
    event,
    URL,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, sessionmaker, with_loader_criteria
from cryptography.fernet import Fernet
from argon2 import PasswordHasher

env = os.environ


def database():
    if env.get("SV_TEST_DB"):
        assert env["SV_TEST_DB"].startswith("sqlite:///")
        return env["SV_TEST_DB"]
    if env.get("MYSQL_USER", "sv_damage_app") == "root":
        raise RuntimeError("Use a dedicated MySQL user")
    return URL.create(
        "mysql+pymysql",
        username=env.get("MYSQL_USER", "sv_damage_app"),
        password=env.get("MYSQL_PASSWORD"),
        host=env.get("MYSQL_HOST", "mysql-container"),
        port=int(env.get("MYSQL_PORT", 3306)),
        database="sv_ai_damage_inspector",
        query={"charset": "utf8mb4"},
    )


engine = create_engine(database(), pool_pre_ping=True, pool_recycle=900)
Session = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()
passwords = PasswordHasher()
storage = Path(env.get("STORAGE_PATH", "/app/storage"))


def cipher():
    return Fernet(env["ENCRYPTION_MASTER_KEY"].encode())


def now():
    return int(time.time())


def uid():
    return secrets.token_hex(16)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def public(row, *exclude):
    return {
        k.name: getattr(row, k.name)
        for k in row.__table__.columns
        if k.name not in exclude
    }


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(190), unique=True, nullable=False)
    password = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False)
    department = Column(String(80), default="")
    telegram = Column(String(30), unique=True)
    telegram_name = Column(String(300))
    telegram_username = Column(String(64))
    telegram_first_seen = Column(BigInteger)
    telegram_last_seen = Column(BigInteger)
    active = Column(Boolean, default=True)


class Login(Base):
    __tablename__ = "sessions"
    id = Column(String(64), primary_key=True)
    user = Column(ForeignKey("users.id"), nullable=False)
    expires = Column(BigInteger, nullable=True)
    csrf = Column(String(64))

    @classmethod
    def valid(cls):
        return cls.expires.is_(None) | (cls.expires > now())

    def expired(self):
        return self.expires is not None and self.expires <= now()


class Vehicle(Base):
    __tablename__ = "vehicles"
    id = Column(Integer, primary_key=True)
    number = Column(String(64), unique=True, nullable=False)
    kind = Column(String(20), nullable=False)
    department = Column(String(80), default="")
    active = Column(Boolean, default=True)


class Provider(Base):
    __tablename__ = "providers"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True)
    adapter = Column(String(30))
    endpoint = Column(String(512))
    model = Column(String(150))
    secret = Column(Text)
    priority = Column(Integer)
    estimated_micros = Column(Integer)
    quality = Column(Integer, default=50)
    requests_per_minute = Column(BigInteger)
    daily_micro_usd = Column(BigInteger)
    enabled = Column(Boolean)
    modes = Column(JSON)
    mapping = Column(JSON)


class TrashSettings(Base):
    __tablename__ = "trash_settings"
    id = Column(Integer, primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False)


class Inspection(Base):
    __tablename__ = "inspections"
    id = Column(Integer, primary_key=True)
    owner = Column(ForeignKey("users.id"), nullable=False)
    department = Column(String(80))
    vehicle = Column(ForeignKey("vehicles.id"))
    purpose = Column(String(180))
    mode = Column(String(20))
    source = Column(String(15))
    status = Column(String(40), index=True, default="DRAFT")
    created = Column(BigInteger, default=now)
    changed = Column(BigInteger, default=now)
    run = Column(String(32), default=uid)
    error = Column(String(200))
    notified = Column(Boolean, default=False)
    deleted_at = Column(BigInteger, index=True)
    deleted_by = Column(Integer)
    bypass_cache = Column(Boolean, default=False)

    def ref(self):
        return f"INS/{time.strftime('%y', time.gmtime(self.created))}-{self.id:06}"


@event.listens_for(Session, "do_orm_execute")
def hide_trashed_inspections(state):
    # Apply to list, aggregate, join, worker and primary-key reads alike.
    if state.is_select and not state.execution_options.get("include_trash"):
        state.statement = state.statement.options(
            with_loader_criteria(Inspection, Inspection.deleted_at.is_(None), include_aliases=True)
        )


class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (UniqueConstraint("inspection", "sha"),)
    id = Column(String(32), primary_key=True, default=uid)
    inspection = Column(ForeignKey("inspections.id"), nullable=False)
    source = Column(String(15))
    telegram_message_id = Column(BigInteger)
    telegram_language = Column(String(2))
    telegram_sent_run = Column(String(32))
    telegram_driver_run = Column(String(32))
    sha = Column(String(64), nullable=False)
    mime = Column(String(30))
    width = Column(Integer)
    height = Column(Integer)
    result = Column(JSON)
    provider = Column(String(100))
    model = Column(String(150))
    duration_ms = Column(Integer)
    error = Column(String(160))


class TelegramTiming(Base):
    """UTC epoch milliseconds for the original upload and accepted replies."""

    __tablename__ = "telegram_timings"
    photo = Column(ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True)
    run = Column(String(32), nullable=False)
    received_ms = Column(BigInteger, nullable=False)
    image_ms = Column(BigInteger)
    driver_start_ms = Column(BigInteger)
    driver_ms = Column(BigInteger)

    def durations(self):
        def elapsed(start, end):
            return (
                end - start
                if start is not None and end is not None and end >= start
                else None
            )

        return dict(
            combined=self.driver_start_ms is None,
            image_ms=elapsed(self.received_ms, self.image_ms),
            driver_send_ms=elapsed(self.driver_start_ms, self.driver_ms),
            after_image_ms=elapsed(self.image_ms, self.driver_ms),
            total_ms=elapsed(self.received_ms, self.driver_ms)
            if self.image_ms is not None
            else None,
            accepted_ms=self.driver_ms,
        )


class Repair(Base):
    __tablename__ = "repairs"
    id = Column(Integer, primary_key=True)
    inspection = Column(ForeignKey("inspections.id"), unique=True)
    technician = Column(String(120))
    notes = Column(Text)
    cost_cents = Column(BigInteger)
    currency = Column(String(3), default="USD", server_default="USD", nullable=False)
    estimated_cents = Column(BigInteger)
    priority = Column(
        String(16), default="NORMAL", server_default="NORMAL", nullable=False
    )
    verified_at = Column(BigInteger)
    updated = Column(BigInteger, default=now)


class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    inspection = Column(ForeignKey("inspections.id"), index=True)
    actor = Column(ForeignKey("users.id"))
    action = Column(String(100))
    note = Column(Text, default="")
    created = Column(BigInteger, default=now)


class Share(Base):
    __tablename__ = "shares"
    id = Column(String(64), primary_key=True)
    inspection = Column(ForeignKey("inspections.id"))
    expires = Column(BigInteger)


class Attempt(Base):
    __tablename__ = "attempts"

    __table_args__ = (
        Index("ix_attempts_created", "created"),
        Index("ix_attempts_provider_model", "provider", "model", "id"),
    )
    input_tokens = Column(BigInteger)
    output_tokens = Column(BigInteger)
    estimated_micros = Column(BigInteger)
    mode = Column(String(20))
    id = Column(Integer, primary_key=True)
    photo = Column(ForeignKey("photos.id"))
    provider = Column(String(100))
    model = Column(String(150))
    duration_ms = Column(Integer)
    outcome = Column(String(64))
    created = Column(BigInteger, default=now)


def audit(db, user, action, item=None, note=""):
    db.add(
        Event(
            actor=user.id if user else None,
            inspection=item.id if item else None,
            action=action,
            note=note,
        )
    )


parts = json.loads(Path(__file__).with_name("components.json").read_text())
catalog = {
    kind: {row["code"]: row["en"] for row in rows} for kind, rows in parts.items()
}
container_parts = {row["code"]: row for row in parts["CONTAINER"]}
for kind, rows in parts.items():
    if len({row["id"] for row in rows}) != len(rows) or len(catalog[kind]) != len(rows):
        raise ValueError(f"Duplicate {kind} component code or ID")
    if any(row["id"] <= 0 or not row["code"].startswith(kind + "_") for row in rows):
        raise ValueError(f"Invalid {kind} component")


class Policy(Base):
    __tablename__ = "analysis_policy"
    id = Column(Integer, primary_key=True)
    settings = Column(JSON)


class Assignment(Base):
    __tablename__ = "vehicle_assignments"
    id = Column(Integer, primary_key=True)
    vehicle = Column(ForeignKey("vehicles.id"), index=True, nullable=False)
    driver = Column(ForeignKey("users.id"), nullable=False)
    assigned = Column(BigInteger, default=now)
    ended = Column(BigInteger)
    actor = Column(ForeignKey("users.id"))


class RepairImage(Base):
    __tablename__ = "repair_images"
    id = Column(String(32), primary_key=True, default=uid)
    repair = Column(ForeignKey("repairs.id"), nullable=False, index=True)
    owner = Column(ForeignKey("users.id"), nullable=False)
    created = Column(BigInteger, default=now)
    mime = Column(String(30))
    stage = Column(String(20))


class Export(Base):
    __tablename__ = "report_exports"
    id = Column(String(32), primary_key=True, default=uid)
    inspection = Column(ForeignKey("inspections.id"), nullable=False)
    owner = Column(ForeignKey("users.id"), nullable=False)
    status = Column(String(20), default="queued")
    updated = Column(BigInteger, default=now, index=True)
    created = Column(BigInteger, default=now)


class Notice(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    owner = Column(ForeignKey("users.id"), nullable=False, index=True)
    inspection = Column(ForeignKey("inspections.id"), nullable=False)
    message = Column(String(180))
    created = Column(BigInteger, default=now)
    seen = Column(Boolean, default=False)


class Revision(Base):
    __tablename__ = "finding_revisions"
    id = Column(Integer, primary_key=True)
    photo = Column(ForeignKey("photos.id"), nullable=False, index=True)
    actor = Column(ForeignKey("users.id"), nullable=False)
    before = Column(JSON)
    after = Column(JSON)
    created = Column(BigInteger, default=now)


class Submission(Base):
    __tablename__ = "submissions"
    id = Column(String(64), primary_key=True)
    fingerprint = Column(String(64), nullable=False)
    inspection = Column(ForeignKey("inspections.id"), nullable=False)


class Reset(Base):
    __tablename__ = "password_resets"
    id = Column(String(64), primary_key=True)
    owner = Column(ForeignKey("users.id"), nullable=False)
    expires = Column(BigInteger, nullable=False)


class TelegramConfig(Base):
    __tablename__ = "telegram_config"
    id = Column(Integer, primary_key=True)
    enabled = Column(Boolean, nullable=False)
    secret = Column(Text)
    username = Column(String(64))
    revision = Column(String(32), nullable=False)


class TelegramConfirmation(Base):
    __tablename__ = "telegram_confirmations"
    inspection = Column(ForeignKey("inspections.id"), primary_key=True)
    bot_id = Column(BigInteger, nullable=False)
    chat_id = Column(BigInteger, nullable=False)
    message_id = Column(BigInteger, nullable=False)
    created = Column(BigInteger, nullable=False, default=now)
    delivered = Column(Boolean, nullable=False, default=False)


class PushKey(Base):
    __tablename__ = "push_key"
    id = Column(Integer, primary_key=True)
    secret = Column(Text, nullable=False)


class PushDevice(Base):
    __tablename__ = "push_devices"
    session_id = Column(ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    endpoint = Column(String(64), unique=True, nullable=False)
    secret = Column(Text, nullable=False)
    sound = Column(Boolean, nullable=False, default=False)


class PushDelivery(Base):
    __tablename__ = "push_deliveries"
    id = Column(Integer, primary_key=True)
    session_id = Column(
        ForeignKey("push_devices.session_id", ondelete="CASCADE"), nullable=False
    )
    inspection = Column(ForeignKey("inspections.id"), nullable=False)
    created = Column(BigInteger, default=now, nullable=False)
    due = Column(BigInteger, default=now, nullable=False, index=True)
    attempts = Column(Integer, default=0, nullable=False)
    __table_args__ = (UniqueConstraint("session_id", "inspection"),)


class TelegramActionSettings(Base):
    __tablename__ = "telegram_action_settings"
    id = Column(Integer, primary_key=True)
    buttons = Column(JSON, nullable=False)


class TelegramReply(Base):
    __tablename__ = "telegram_replies"
    id = Column(String(32), primary_key=True, default=uid)
    photo = Column(ForeignKey("photos.id", ondelete="CASCADE"), nullable=False)
    run = Column(String(32), nullable=False)
    buttons = Column(JSON, nullable=False)
    rating = Column(String(4))
    retried = Column(Boolean, nullable=False, default=False)
    __table_args__ = (UniqueConstraint("photo", "run"),)


class TelegramGroup(Base):
    __tablename__ = "telegram_group"
    id = Column(Integer, primary_key=True)
    chat = Column(BigInteger, nullable=False)
    bot = Column(BigInteger, nullable=False)
    title = Column(String(255), nullable=False)
    enabled = Column(Boolean, nullable=False)
    alerts = Column(Boolean, nullable=False)
    revision = Column(String(32), nullable=False, default=uid)


class GroupDelivery(Base):
    __tablename__ = "telegram_group_delivery"
    photo = Column(ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True)
    revision = Column(String(32), nullable=False, index=True)
    sender = Column(BigInteger, nullable=False)
    forwarded = Column(BigInteger)
    flagged = Column(BigInteger)
    forwarded_ms = Column(BigInteger)
    flagged_ms = Column(BigInteger)
    attempts = Column(Integer, nullable=False, default=0)
    due = Column(BigInteger, index=True, default=now)
    error = Column(String(80))


class VisionWait(Base):
    __tablename__ = "vision_wait"
    photo = Column(ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True)
    route = Column(String(64), nullable=False)
    due = Column(BigInteger, nullable=False)
    used = Column(Integer, nullable=False)
