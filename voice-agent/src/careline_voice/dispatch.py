"""Place an outbound CareLine call by dispatching the agent into a new room.

The scheduler (Brain) does the same thing from TypeScript with the LiveKit server
SDK: createDispatch(room, "careline", {metadata: JSON}). See contracts/CONTRACT.md.

    uv run careline-call checkin --patient p_amaka
    uv run careline-call family_alert --patient p_amaka --reason pre_eclampsia_headache_vision
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid

from livekit import api

from .config import AGENT_NAME
from .schema import CallType


async def place_call(call_type: CallType, patient_id: str, reason: str = "", call_id: str = "") -> dict:
    call_id = call_id or f"call_{uuid.uuid4().hex[:12]}"
    room = f"careline-{call_type.value}-{call_id}"
    metadata = {"call_type": call_type.value, "patient_id": patient_id, "call_id": call_id}
    if reason:
        metadata["reason"] = reason
    async with api.LiveKitAPI() as lk:  # reads LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET
        d = await lk.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(agent_name=AGENT_NAME, room=room, metadata=json.dumps(metadata))
        )
    return {"dispatch_id": d.id, "room": room, **metadata}


def main() -> None:
    from . import config  # noqa: F401  (loads .env)

    p = argparse.ArgumentParser(description="Place an outbound CareLine call")
    p.add_argument("call_type", choices=[CallType.CHECKIN.value, CallType.FAMILY_ALERT.value])
    p.add_argument("--patient", required=True, help="patient id")
    p.add_argument("--reason", default="", help="rule that triggered a family alert")
    a = p.parse_args()
    print(json.dumps(asyncio.run(place_call(CallType(a.call_type), a.patient, a.reason)), indent=2))


if __name__ == "__main__":
    main()
