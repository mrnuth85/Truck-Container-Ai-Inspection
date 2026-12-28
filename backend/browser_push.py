"""Session-scoped Web Push. Only subscription hashes leave encrypted storage."""

import base64
import json
import logging
import re

import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization as ser
from pydantic import BaseModel, Field
from pywebpush import webpush, WebPushException
from sqlalchemy.exc import IntegrityError

from db import (
    Session,
    Inspection,
    User,
    Login,
    PushDevice,
    PushKey,
    PushDelivery,
    now,
    cipher,
    digest,
    env,
)
from workflow import ADMINS, require


def public_key(db):
    row = db.get(PushKey, 1)
    if not row:
        private = ec.generate_private_key(ec.SECP256R1())
        raw = private.private_bytes(
            ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption()
        )
        row = PushKey(id=1, secret=cipher().encrypt(raw).decode())
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = db.get(PushKey, 1)
    key = ser.load_der_private_key(cipher().decrypt(row.secret), password=None)
    raw = key.public_key().public_bytes(
        ser.Encoding.X962, ser.PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class Keys(BaseModel):
    p256dh: str = Field(max_length=92)
    auth: str = Field(max_length=26)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=4096)
    keys: Keys
    sound: bool = False


def register(db, session_id, data):
    endpoint = data.endpoint
    # Browser endpoints are sensitive, user-supplied URLs. Never relay to arbitrary hosts.
    allowed = r"https://(?:fcm\.googleapis\.com|jmt17\.google\.com|updates\.push\.services\.mozilla\.com|(?:[a-z0-9-]+\.)?push\.apple\.com|[a-z0-9-]+\.notify\.windows\.com)/[!-~]+"
    require(
        re.fullmatch(allowed, endpoint)
        and "#" not in endpoint
        and chr(92) not in endpoint,
        "Unsupported push service",
        422,
    )
    try:

        def decode(value):
            return base64.b64decode(
                value + "=" * (-len(value) % 4), altchars=b"-_", validate=True
            )

        pub = decode(data.keys.p256dh)
        require(
            len(pub) == 65 and len(decode(data.keys.auth)) == 16,
            "Invalid browser subscription",
            422,
        )
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub)
    except ValueError:
        require(False, "Invalid browser subscription", 422)
    public_key(db)
    hashed = digest(endpoint)
    db.query(PushDevice).filter(
        PushDevice.endpoint == hashed, PushDevice.session_id != session_id
    ).delete()
    device = db.get(PushDevice, session_id) or PushDevice(session_id=session_id)
    device.endpoint = hashed
    device.secret = (
        cipher().encrypt(data.model_dump_json(exclude={"sound"}).encode()).decode()
    )
    device.sound = data.sound
    db.add(device)
    db.commit()
    return {"enabled": True}


def enqueue(db, item):
    queued = False
    for (sid,) in (
        db.query(PushDevice.session_id)
        .join(Login, Login.id == PushDevice.session_id)
        .join(User, User.id == Login.user)
        .filter(Login.valid(), User.active.is_(True), User.role.in_(ADMINS))
    ):
        db.add(PushDelivery(session_id=sid, inspection=item.id))
        queued = True
    return queued


def dispatch_push(inspection):
    try:
        from jobs import browser_alerts

        browser_alerts.apply_async(args=[inspection], retry=False)
    except Exception:
        logging.warning("Browser alert queued for scheduled recovery")


class DirectSession(requests.Session):
    def post(self, url, **kwargs):
        return super().post(url, allow_redirects=False, **kwargs)


def send(device, secret, payload):
    try:
        with DirectSession() as client:
            response = webpush(
                subscription_info=json.loads(cipher().decrypt(device.secret)),
                data=json.dumps(dict(payload, sound=device.sound)),
                vapid_private_key=base64.urlsafe_b64encode(
                    cipher().decrypt(secret)
                ).decode(),
                vapid_claims={
                    "sub": env.get("VAPID_SUBJECT", "mailto:admin@sv-damage.local")
                },
                ttl=300,
                timeout=5,
                requests_session=client,
            )
        return response.status_code
    except WebPushException as exc:
        return getattr(exc.response, "status_code", 503)
    except Exception:
        # Provider exceptions can contain the capability URL.
        logging.warning("Browser push delivery failed")
        return 503


def deliver(inspection=None):
    with Session() as db:
        query = db.query(PushDelivery.id).filter(PushDelivery.due <= now())
        if inspection is not None:
            query = query.filter_by(inspection=inspection)
        ids = [i for (i,) in query.order_by(PushDelivery.id).limit(100)]
    for ident in ids:
        with Session.begin() as db:
            job = (
                db.query(PushDelivery)
                .filter(PushDelivery.id == ident, PushDelivery.due <= now())
                .with_for_update()
                .first()
            )
            if not job:
                continue
            login = db.get(Login, job.session_id)
            user = db.get(User, login.user) if login else None
            device = db.get(PushDevice, job.session_id)
            if (
                not device
                or not login
                or login.expired()
                or not user
                or not user.active
                or user.role not in ADMINS
                or job.created < now() - 300
            ):
                db.delete(job)
                continue
            job.attempts += 1
            job.due = now() + 30
            item = db.get(Inspection, job.inspection)
            if not item:
                db.delete(job)
                continue
            payload = dict(id=item.id, ref=item.ref(), source=item.source)
            secret = db.get(PushKey, 1).secret
        status = send(device, secret, payload)
        with Session.begin() as db:
            if status in (404, 410):
                db.query(PushDevice).filter_by(
                    session_id=device.session_id, endpoint=device.endpoint
                ).delete()
            if status not in (408, 429) and status < 500 or job.attempts >= 4:
                db.query(PushDelivery).filter_by(id=ident).delete()
            if not 200 <= status < 300:
                logging.warning("Push service returned status %s", status)
