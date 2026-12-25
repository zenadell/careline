"""Real SMS. Without the keys of a service nothing is sent and everything says "simulated".

1. Sendchamp (CARELINE_SENDCHAMP_KEY), a Nigerian service: reaches every Nigerian number. We make the sign-in code and keep only its hash.
2. Twilio (CARELINE_TWILIO_*), when the first is not set or did not take the message. Its Verify service makes, sends and checks the code.
   A free Twilio account sends only to numbers that were confirmed there, so it cannot serve mothers who sign up.
Alerts to the clinic are ordinary messages. With Twilio they also need a sender (CARELINE_TWILIO_FROM)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import hash_token, mask_phone, normalize_phone
from ..db import TenantContext, after_commit, transaction
from ..models import Notification

log = logging.getLogger("careline.sms")
BY_TWILIO = "twilio"  # stands where the hash of our own code would be
transport: httpx.AsyncBaseTransport | None = None  # the tests put their own Twilio here
state = {"sent": 0, "last_error": None}


TOO_MANY = 60203  # Twilio's own limit for one phone: five codes in ten minutes
NOT_THIS_NUMBER = {21608, 21219}  # nothing is wrong with the number: a free account may not send to it


class SmsError(Exception):
    """The message was not accepted, or the service could not be reached."""

    def __init__(self, why: str, code: int | None = None) -> None:
        super().__init__(why)
        self.code = code


def _has_verify() -> bool:
    s = get_settings()
    return bool(s.twilio_account_sid and s.twilio_auth_token and s.twilio_verify_sid)


def can_send_codes() -> bool:
    return bool(get_settings().sendchamp_key) or _has_verify()


def is_demo_number(phone: str | None) -> bool:
    """The made-up numbers of the demo patients and clinics (+234 800 000 0xxx). No SMS and no call can reach them."""
    return (phone or "").startswith("+2348000000")


def can_send_alerts(clinic_phone: str | None) -> bool:
    s = get_settings()
    return bool(s.sendchamp_key or s.twilio_account_sid and s.twilio_auth_token and s.twilio_from) and not is_demo_number(clinic_phone)


async def _by_sendchamp(phone: str, body: str) -> None:
    """`dnd`: also reaches a number that has blocked advertising, as many in Nigeria have."""
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=15, transport=transport) as http:
            r = await http.post("https://api.sendchamp.com/api/v1/sms/send", headers={"authorization": f"Bearer {s.sendchamp_key}"},
                                json={"to": [phone.lstrip("+")], "message": body, "sender_name": s.sendchamp_sender, "route": "dnd"})
    except httpx.HTTPError as e:
        raise SmsError(type(e).__name__) from None
    said = r.json() if "json" in r.headers.get("content-type", "") else {}
    if r.status_code >= 400 or said.get("status") != "success":
        why = {401: "the key is wrong", 407: "the key is wrong", 403: "no money left"}.get(r.status_code, r.status_code)  # its own text can repeat the phone number
        raise SmsError(f"Sendchamp: {why}")


async def _post(url: str, data: dict[str, str]) -> httpx.Response:
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=15, transport=transport) as http:
            r = await http.post(url, data=data, auth=(s.twilio_account_sid, s.twilio_auth_token))
    except httpx.HTTPError as e:
        raise SmsError(type(e).__name__) from None
    if r.status_code >= 400 and r.status_code != 404:
        # Twilio's own error number only: its text can repeat the phone number.
        code = r.json().get("code") if "json" in r.headers.get("content-type", "") else None
        raise SmsError(f"Twilio error {code or r.status_code}", code)
    return r


async def send_code(phone: str, code: str) -> str:
    """She waits for this, so that her page can say at once if no SMS can go to her number. Returns the hash to compare with."""
    if get_settings().sendchamp_key:
        try:
            await _by_sendchamp(phone, f"{code} is your CareLine code. It works for {get_settings().otp_ttl_minutes} minutes. Do not give it to anybody.")
            state["sent"] += 1
            state["last_error"] = None
            return hash_token(code)
        except SmsError as e:
            state["last_error"] = str(e)
            if not _has_verify():
                raise
            log.error("a sign-in code to %s goes through Twilio instead: %s", mask_phone(phone), e)
    sid = get_settings().twilio_verify_sid
    try:
        r = await _post(f"https://verify.twilio.com/v2/Services/{sid}/Verifications", {"To": phone, "Channel": "sms"})
        if r.status_code == 404:
            raise SmsError("the Verify service was not found")
    except SmsError as e:
        state["last_error"] = str(e)
        raise
    state["sent"] += 1
    state["last_error"] = None
    return BY_TWILIO


async def code_is_right(phone: str, code: str) -> bool:
    sid = get_settings().twilio_verify_sid
    r = await _post(f"https://verify.twilio.com/v2/Services/{sid}/VerificationCheck", {"To": phone, "Code": code})
    return r.status_code < 300 and r.json().get("status") == "approved"  # 404: expired, used, or too many tries


async def send_text(phone: str, body: str) -> None:
    s = get_settings()
    if s.sendchamp_key:
        return await _by_sendchamp(phone, body)
    sender = {"MessagingServiceSid" if s.twilio_from.startswith("MG") else "From": s.twilio_from}
    r = await _post(f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json",
                    {"To": phone, "Body": body} | sender)
    if r.status_code == 404:
        raise SmsError("the Twilio account was not found")


async def _try(send: Awaitable[None], phone: str) -> bool:
    try:
        await send
    except SmsError as e:
        state["last_error"] = str(e)
        log.error("SMS to %s was not sent: %s", mask_phone(phone), e)
        return False
    state["sent"] += 1
    state["last_error"] = None
    return True


def alert_soon(db: AsyncSession, notification: Notification, clinic_phone: str, body: str) -> None:
    notification_id, hospital_id = notification.id, notification.hospital_id

    async def job() -> None:
        try:
            phone = normalize_phone(clinic_phone)
        except ValueError:
            state["last_error"], ok = "a clinic has no valid phone number", False
        else:
            ok = await _try(send_text(phone, body), phone)
        await _record(notification_id, hospital_id, "sent" if ok else "failed")
    after_commit(db, job)


async def _record(notification_id: uuid.UUID, hospital_id: uuid.UUID, status: str) -> None:
    async with transaction(TenantContext(hospital_id=hospital_id, scope="system")) as db:
        (await db.get(Notification, notification_id)).status = status
