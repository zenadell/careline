"""Rings a phone while its CareLine page is closed: a notification through the browser's own push service (Web Push, RFC 8030/8291/8292).

It needs no account anywhere, no SMS and no phone line, so it reaches every phone that has said yes once. The push service (Google's for
Chrome) cannot read the message, and the message says only that CareLine is calling: a locked phone shows it to whoever looks at it."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import TenantContext, after_commit, transaction
from ..models import Call, EmergencyContact, Patient, Session
from ..schemas import RingIn
from . import call_settings, voice_line

log = logging.getLogger("careline.push")

# Only the push services of real browsers. The address comes from the visitor, and this server must not be sent anywhere else.
SERVICES = ("fcm.googleapis.com", ".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")
LOOKS, AGAIN_AFTER, AT_MOST = 1.0, 7.0, 8  # seconds between looks at the call, seconds between rings, rings


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _raw(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _derive(length: int, salt: bytes | None, secret: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


@lru_cache
def _our_key() -> ec.EllipticCurvePrivateKey:
    """Made from a secret this server has already. It must stay the same: phones have said yes to this key only."""
    n = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551  # the order of P-256
    seed = _derive(48, None, base64.b64decode(get_settings().blind_index_key), b"careline web push")
    return ec.derive_private_key(int.from_bytes(seed) % (n - 1) + 1, ec.SECP256R1())


def public_key() -> str:
    return _b64(_point(_our_key().public_key()))


def allowed(endpoint: str) -> bool:
    try:
        u = urlsplit(endpoint)
        host = u.hostname or ""
        return (u.scheme == "https" and u.port is None and "@" not in u.netloc
                and any(host.endswith(s) if s.startswith(".") else host == s for s in SERVICES))
    except ValueError:
        return False


def seal(message: dict, p256dh: str, auth: str) -> bytes:
    """RFC 8291: only this one browser can open it."""
    theirs, one_time, salt = _raw(p256dh), ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
    shared = one_time.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    ours = _point(one_time.public_key())
    secret = _derive(32, _raw(auth), shared, b"WebPush: info\0" + theirs + ours)
    key, nonce = _derive(16, salt, secret, b"Content-Encoding: aes128gcm\0"), _derive(12, salt, secret, b"Content-Encoding: nonce\0")
    return salt + (4096).to_bytes(4) + bytes([len(ours)]) + ours + AESGCM(key).encrypt(nonce, json.dumps(message).encode() + b"\x02", None)


async def send(http: httpx.AsyncClient, to: dict, message: dict, seconds: int) -> bool:
    """False: this phone has taken its yes back, or the browser is gone."""
    u = urlsplit(to["endpoint"])
    pass_ = jwt.encode({"aud": f"https://{u.netloc}", "exp": int(time.time()) + 3600, "sub": get_settings().site_url}, _our_key(), algorithm="ES256")
    r = await http.post(to["endpoint"], content=seal(message, to["p256dh"], to["auth"]), headers={
        "Authorization": f"vapid t={pass_}, k={public_key()}", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
        "TTL": str(seconds), "Urgency": "high"})
    if r.status_code in (404, 410):
        return False
    if not r.is_success:
        log.warning("a push service (%s) answered %s", u.hostname, r.status_code)
    return True


# --- the phone says yes --------------------------------------------------------------------------------------------------

async def remember(db: AsyncSession, session_id: uuid.UUID, phone: RingIn) -> None:
    """It belongs to this sign-in: after signing out, or on a phone that is not hers any more, nothing rings."""
    to = {"endpoint": phone.endpoint, "p256dh": phone.p256dh, "auth": phone.auth}
    try:
        usable = allowed(phone.endpoint) and seal({}, phone.p256dh, phone.auth)
    except ValueError:  # not a key
        usable = False
    if not usable:
        raise HTTPException(422, "This browser cannot be rung")
    (await db.get(Session, session_id)).push_to = json.dumps(to)

    async def show_that_it_works() -> None:
        await _to_all([(session_id, to)], {"kind": "ready"}, 60)
    if phone.show:
        after_commit(db, show_that_it_works)


async def forget(db: AsyncSession, session_id: uuid.UUID) -> None:
    (await db.get(Session, session_id)).push_to = None


# --- it rings ------------------------------------------------------------------------------------------------------------

def _http() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=8, follow_redirects=False)


async def _to_all(phones: list[tuple[uuid.UUID, dict]], message: dict, seconds: int) -> None:
    async with _http() as http:
        done = await asyncio.gather(*(send(http, to, message, seconds) for _, to in phones), return_exceptions=True)
    for (session_id, _), ok in zip(phones, done):
        if isinstance(ok, Exception):
            log.warning("could not reach a push service: %s", type(ok).__name__)
        elif not ok:
            async with transaction(TenantContext(scope="system")) as db:
                await forget(db, session_id)


async def _phones(db: AsyncSession, call: Call) -> tuple[str, list[tuple[uuid.UUID, dict]]]:
    if call.call_type == "family_alert":
        portal = "family"
        contact = (await db.execute(select(EmergencyContact).where(EmergencyContact.patient_id == call.patient_id))).scalars().first()
        whose = [i for i in (contact.phone_index, contact.guest_index) if i] if contact else []
    else:
        portal, whose = "mother", [(await db.get(Patient, call.patient_id)).phone_index]
    rows = (await db.execute(select(Session.id, Session.push_to).where(
        Session.portal == portal, Session.mother_phone_index.in_(whose), Session.push_to.is_not(None), Session.revoked_at.is_(None),
        Session.expires_at > datetime.now(timezone.utc)).order_by(Session.last_seen_at.desc()).limit(10))).all()
    return portal, [(i, json.loads(to)) for i, to in rows]


def _nurses(hospitals: set[uuid.UUID]):
    return (Session.portal == "hospital", Session.hospital_id.in_(hospitals), Session.push_to.is_not(None), Session.revoked_at.is_(None),
            Session.expires_at > datetime.now(timezone.utc))


async def a_nurse_can_be_rung(hospital_id: uuid.UUID) -> bool:
    """Somebody there has said yes, and has used CareLine today. An older yes may be a computer that is switched off, and the patient waits."""
    async with transaction(TenantContext(scope="system")) as db:
        return (await db.execute(select(Session.id).where(
            *_nurses({hospital_id}), Session.last_seen_at > datetime.now(timezone.utc) - timedelta(hours=12)).limit(1))).first() is not None


async def tell_nurses(hospitals: set[uuid.UUID], kind: str) -> set[uuid.UUID]:
    """Every phone or computer on which a nurse has said yes, also if she is signed out by now because nobody used the page: an emergency
    does not wait for that. Without a name: a locked phone shows it to everybody. Returns the hospitals where something rang."""
    if not hospitals:
        return set()
    async with transaction(TenantContext(scope="system")) as db:
        rows = (await db.execute(select(Session.id, Session.push_to, Session.hospital_id).where(
            *_nurses(hospitals)).order_by(Session.last_seen_at.desc()).limit(30))).all()
    if rows:
        await _to_all([(i, json.loads(to)) for i, to, _ in rows], {"kind": kind, "portal": "hospital"}, 20 if kind in ("nurse", "calling") else 60)
    return {h for _, _, h in rows}


def ring(call_id: uuid.UUID, hospital_id: uuid.UUID, seconds: float | None = None) -> None:
    """In the background, for as long as this call rings. `seconds`: for a call that rings shorter than the call settings say."""
    voice_line.in_background(_ring(call_id, hospital_id, seconds))


async def _ring(call_id: uuid.UUID, hospital_id: uuid.UUID, seconds: float | None) -> None:
    rung, last = 0, 0.0
    while True:
        async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
            call, settings = await db.get(Call, call_id), await call_settings.load(db)
            portal, phones = await _phones(db, call)
        lasts = timedelta(seconds=seconds) if seconds else timedelta(minutes=settings.ring_minutes)
        over = datetime.now(timezone.utc) - call.created_at > lasts
        if not phones:
            return
        if call.status == "in_progress":
            if rung and len(phones) > 1:  # the other phones must not go on asking
                await _to_all(phones, {"kind": "answered", "portal": portal}, 60)
            return
        if call.status != "ringing" or over:
            if rung and not call.started_at:
                await _to_all(phones, {"kind": "missed", "portal": portal}, 6 * 3600)
            return
        # The same moment at which the page itself rings: whoever taps the notification finds a ringing phone.
        if (call.nurse_id or voice_line.may_ring(call, settings.agent_place)) and rung < AT_MOST and time.monotonic() - last >= AGAIN_AFTER:
            rung, last = rung + 1, time.monotonic()
            await _to_all(phones, {"kind": "ringing", "portal": portal}, 20)
        await asyncio.sleep(LOOKS)
