"""Real SMS. Without the keys of a service nothing is sent and everything says "simulated".

Sign-in codes, the first way that works:
1. Our own Android phone (CARELINE_ANDROID_SMS_USER, _PASSWORD) with the free app SMS Gateway: every number, without any computer.
   Here we make the code and keep its hash.
2. eBulkSMS (CARELINE_EBULKSMS_USER, _KEY), a Nigerian company: every Nigerian number. Here too the code is ours.
3. Twilio Verify (CARELINE_TWILIO_*). A free account sends only to numbers that were confirmed there, and says so at once for the others.
4. Message Central VerifyNow (CARELINE_VERIFYNOW_TOKEN). The last one: it accepts every number, but on 25 Dec 2026 none of its codes arrived.
The last two make the code, send it and check it, so we never hold it.
Alerts to the clinic are ordinary messages through Twilio and also need a sender (CARELINE_TWILIO_FROM)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import hash_token, mask_phone, new_otp, normalize_phone
from ..db import TenantContext, after_commit, transaction
from ..models import Notification

log = logging.getLogger("careline.sms")
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs whole addresses, and VerifyNow wants the phone and the code in them
BY_TWILIO, BY_VERIFYNOW = "twilio", "verifynow:"  # stand where the hash of our own code would be. The second with their number for it
transport: httpx.AsyncBaseTransport | None = None  # the tests put their own Twilio here
state = {"sent": 0, "last_error": None}


STILL_GOOD = 506  # VerifyNow: it does not send a second code while the first is still good
TOO_MANY = {60203, STILL_GOOD, 800}  # Twilio: five codes in ten minutes. VerifyNow: too many
ANDROID_LOOKS, ANDROID_WAITS = 15, 1.0  # seconds the Android phone has to send a code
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
    s = get_settings()
    return bool(s.android_sms_user or s.ebulksms_key or s.verifynow_token) or _has_verify()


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


def _our_code() -> tuple[str, str]:
    code = new_otp()
    return f"{code} is your CareLine code. It works for {get_settings().otp_ttl_minutes} minutes. Do not give it to anybody.", hash_token(code)


async def _by_our_android(phone: str) -> str:
    """The app takes it from sms-gate.app, so wait until the phone has really sent it: it could be off."""
    s, (text, kept) = get_settings(), _our_code()
    url, mine = "https://api.sms-gate.app/3rdparty/v1/messages", uuid.uuid4().hex[:21]
    try:
        async with httpx.AsyncClient(timeout=15, transport=transport, auth=(s.android_sms_user, s.android_sms_password)) as http:
            r = await http.post(url, json={"id": mine, "textMessage": {"text": text}, "phoneNumbers": [phone], "ttl": 60, "priority": 100,
                                           "withDeliveryReport": False})
            if r.status_code >= 400:
                raise SmsError(f"our Android phone: error {r.status_code}")
            state = "Pending"
            for _ in range(ANDROID_LOOKS):
                await asyncio.sleep(ANDROID_WAITS)
                r = await http.get(f"{url}/{mine}")
                state = r.json().get("state", state) if r.status_code == 200 else state
                if state in ("Sent", "Delivered"):
                    return kept
                if state not in ("Pending", "Processed"):
                    raise SmsError(f"our Android phone: {state}")
            if state == "Processed":  # the phone has it and only did not say more
                return kept
            await http.delete(f"{url}/{mine}")  # so that it does not send an old code when it comes back
    except httpx.HTTPError as e:
        raise SmsError(f"our Android phone: {type(e).__name__}") from None
    raise SmsError("our Android phone is off")


async def _by_ebulksms(phone: str) -> str:
    s, (text, kept) = get_settings(), _our_code()
    message = {"SMS": {"auth": {"username": s.ebulksms_user, "apikey": s.ebulksms_key},
                       "message": {"sender": "CareLine", "messagetext": text, "flash": "0"},
                       "recipients": {"gsm": [{"msidn": phone.removeprefix("+"), "msgid": uuid.uuid4().hex}]},
                       "dndsender": "1"}}  # also to numbers on the Do Not Disturb list
    try:
        async with httpx.AsyncClient(timeout=20, transport=transport) as http:
            r = await http.post("https://api.ebulksms.com/sendsms.json", json=message)
            said = r.json().get("response", {})
    except (httpx.HTTPError, ValueError) as e:
        raise SmsError(f"eBulkSMS: {type(e).__name__}") from None
    if said.get("status") != "SUCCESS" or str(said.get("totalsent", "1")) == "0":
        raise SmsError(f"eBulkSMS: {str(said.get('status') or r.status_code)[:40]}")
    return kept


async def _by_twilio(phone: str) -> str:
    sid = get_settings().twilio_verify_sid
    r = await _post(f"https://verify.twilio.com/v2/Services/{sid}/Verifications", {"To": phone, "Channel": "sms"})
    if r.status_code == 404:
        raise SmsError("the Verify service was not found")
    return BY_TWILIO


def _way_of(kept: str) -> str:
    return "twilio" if kept == BY_TWILIO else "verifynow" if kept.startswith(BY_VERIFYNOW) else "ours"


async def send_code(phone: str, lost: str | None = None) -> str:
    """She waits for this, so that her page can say at once if no SMS can go to her number. Returns what `code_is_right` needs.
    `lost`: what this returned for a code that never seems to have come. The way it went is now the last one to try: a service can say
    that it has sent an SMS and the network still drops it."""
    s, nigerian = get_settings(), phone.startswith("+234")
    ways = [("ours", _by_our_android)] if s.android_sms_user else []
    ways += [("ours", _by_ebulksms)] if s.ebulksms_user and s.ebulksms_key and nigerian else []
    ways += [("twilio", _by_twilio)] if _has_verify() else []
    ways += [("verifynow", _by_verifynow)] if s.verifynow_token and nigerian else []
    if lost:
        ways.sort(key=lambda way: way[0] == _way_of(lost))
    why = SmsError("no SMS service is set")
    for name, way in ways:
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
            log.warning("a sign-in code to %s went by %s", mask_phone(phone), way.__name__.removeprefix("_by_"))  # a warning, so that the live log shows it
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
