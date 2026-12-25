"""For the Mac that sends our sign-in codes through its iPhone (services/sms_phone.py, scripts/sms_phone.py). Not for the frontend."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from ..config import get_settings
from ..crypto import constant_time_equals, hash_token
from ..schemas import Strict
from ..services import sms_phone


async def our_phone(request: Request) -> None:
    token, ours = request.headers.get("authorization", "").removeprefix("Bearer ").strip(), get_settings().sms_phone_token
    if not ours or not token or not constant_time_equals(hash_token(token), hash_token(ours)):
        raise HTTPException(401, "Invalid token")


router = APIRouter(prefix="/api/sms-phone", tags=["sms-phone"], dependencies=[Depends(our_phone)])


class DoneIn(Strict):
    id: str = Field(max_length=40)
    why: str = Field(default="", pattern=r"^[a-z0-9 -]{0,60}$")  # it goes into our log, so no message and no phone number


@router.post("/next")
async def next_message():
    """Waits up to 20 seconds for something to send."""
    message = await sms_phone.next_message()
    return {"id": message.id, "to": message.to, "text": message.text} if message else {"id": None}


@router.post("/done")
async def done(body: DoneIn):
    return {"ok": sms_phone.done(body.id, body.why)}
