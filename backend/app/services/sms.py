"""Real SMS. Without the keys of a service nothing is sent and everything says "simulated".

Sign-in codes: the service makes the code, sends it and checks it, so we never hold it.
1. Message Central VerifyNow (CARELINE_VERIFYNOW_TOKEN): every number, no approved sender needed.
2. Twilio Verify (CARELINE_TWILIO_*), when the first is not set or did not take the message. A free Twilio account sends only to numbers
   that were confirmed there, so it cannot serve mothers who sign up.
Alerts to the clinic are ordinary messages through Twilio and also need a sender (CARELINE_TWILIO_FROM)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import mask_phone, normalize_phone
from ..db import TenantContext, after_commit, transaction
from ..models import Notification

log = logging.getLogger("careline.sms")
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs whole addresses, and VerifyNow wants the phone and the code in them
BY_TWILIO, BY_VERIFYNOW = "twilio", "verifynow:"  # stand where the hash of our own code would be. The second with their number for it
transport: httpx.AsyncBaseTransport | None = None  # the tests put their own Twilio here
state = {"sent": 0, "last_error": None}


STILL_GOOD = 506  # VerifyNow: it does not send a second code while the first is still good
TOO_MANY = {60203, STILL_GOOD, 800}  # Twilio: five codes in ten minutes. VerifyNow: too many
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
    return bool(get_settings().verifynow_token) or _has_verify()


def is_demo_number(phone: str | None) -> bool:
    """The made-up numbers of the demo patients and clinics (+234 800 000 0xxx). No SMS and no call can reach them."""
    return (phone or "").startswith("+2348000000")


def can_send_alerts(clinic_phone: str | None) -> bool:
    s = get_settings()
    return bool(s.twilio_account_sid and s.twilio_auth_token and s.twilio_from) and not is_demo_number(clinic_phone)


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


async def _verifynow(method: str, path: str, params: dict[str, str]) -> tuple[int, dict]:
    """Their answer code (200 is good) and what they say about this number."""
    try:
        async with httpx.AsyncClient(timeout=15, transport=transport) as http:
            r = await http.request(method, f"https://cpaas.messagecentral.com/verification/v3/{path}", params=params,
                                   headers={"authToken": get_settings().verifynow_token})
    except httpx.HTTPError as e:
        raise SmsError(type(e).__name__) from None
    said = r.json() if "json" in r.headers.get("content-type", "") else {}
    data = said.get("data") or {}
    return int(data.get("responseCode") or said.get("responseCode") or r.status_code), data


async def _by_verifynow(phone: str) -> str:
    code, data = await _verifynow("POST", "send", {"countryCode": "234", "flowType": "SMS", "otpLength": "6",
                                                   "mobileNumber": phone.removeprefix("+234")})
    if code != 200 or not data.get("verificationId"):
        raise SmsError(f"VerifyNow error {code}", code)
    return f"{BY_VERIFYNOW}{data['verificationId']}"


async def _by_twilio(phone: str) -> str:
    sid = get_settings().twilio_verify_sid
    r = await _post(f"https://verify.twilio.com/v2/Services/{sid}/Verifications", {"To": phone, "Channel": "sms"})
    if r.status_code == 404:
        raise SmsError("the Verify service was not found")
    return BY_TWILIO


async def send_code(phone: str) -> str:
    """She waits for this, so that her page can say at once if no SMS can go to her number. Returns what `code_is_right` needs."""
    ways = [_by_verifynow] if get_settings().verifynow_token and phone.startswith("+234") else []
    ways += [_by_twilio] if _has_verify() else []
    why = SmsError("no SMS service is set")
    for way in ways:
        try:
            kept = await way(phone)
        except SmsError as e:
            why, state["last_error"] = e, str(e)
            if e.code in TOO_MANY:
                break
            log.error("no sign-in code to %s: %s", mask_phone(phone), e)
        else:
            state["sent"] += 1
            state["last_error"] = None
            return kept
    raise why


def by_service(kept: str) -> bool:
    return kept == BY_TWILIO or kept.startswith(BY_VERIFYNOW)


async def code_is_right(kept: str, phone: str, code: str) -> bool:
    if kept.startswith(BY_VERIFYNOW):
        answer, data = await _verifynow("GET", "validateOtp", {"verificationId": kept.removeprefix(BY_VERIFYNOW), "code": code})
        if answer in (400, 505, 700, 702, 703, 705, 800):  # wrong, used, too old, or too many tries
            return False
        if answer != 200:
            raise SmsError(f"VerifyNow error {answer}", answer)
        return data.get("verificationStatus") == "VERIFICATION_COMPLETED"
    sid = get_settings().twilio_verify_sid
    r = await _post(f"https://verify.twilio.com/v2/Services/{sid}/VerificationCheck", {"To": phone, "Code": code})
    return r.status_code < 300 and r.json().get("status") == "approved"  # 404: expired, used, or too many tries


async def send_text(phone: str, body: str) -> None:
    s = get_settings()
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
