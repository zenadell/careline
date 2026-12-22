"""LiveKit worker: runs every CareLine phone call.

    uv run python -m careline_voice.worker dev       # local development
    uv run python -m careline_voice.worker console   # talk to it with your mic, no phone needed
    uv run python -m careline_voice.worker start     # production

Outbound calls (check-in, family alert) arrive as explicit dispatches with JSON
metadata. Inbound calls to the CareLine number arrive through a LiveKit SIP
dispatch rule with no metadata, and are treated as the emergency line.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
import logging
import os

from livekit import api
from livekit.agents import AgentServer, AgentSession, JobContext, cli
from livekit.plugins import google

from .agent import CareLineAgent
from .config import AGENT_NAME, Settings, make_backend
from .controller import CallController
from .prompts import checkin_instructions, emergency_instructions, family_alert_instructions
from .schema import CallContext, CallType

log = logging.getLogger("careline.worker")
settings = Settings()
server = AgentServer()


def _realtime_model() -> google.realtime.RealtimeModel:
    kwargs = {"voice": settings.voice, "temperature": 0.6}
    if settings.gemini_live_model:
        kwargs["model"] = settings.gemini_live_model
    return google.realtime.RealtimeModel(**kwargs)


def _transcript(session: AgentSession) -> list[dict]:
    out = []
    for item in session.history.items:
        if getattr(item, "type", "") == "message" and item.text_content:
            out.append({"role": item.role, "text": item.text_content})
    return out


async def _auto_family_call(controller: CallController) -> None:
    """Local mode stand-in for the Brain: ring the emergency contact on red."""
    if not (settings.backend == "local" and settings.auto_family_call):
        return
    if controller.call_type != CallType.CHECKIN or not controller.patient:
        return
    if not controller.patient.emergency_contact:
        return
    from .dispatch import place_call

    reason = ",".join(controller.triage.matched_rules) if controller.triage else ""
    try:
        info = await place_call(CallType.FAMILY_ALERT, controller.patient.id, reason)
        log.warning("family alert call dispatched: %s", info)
    except Exception:
        log.exception("could not dispatch family alert call")


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    meta = json.loads(ctx.job.metadata or "{}")
    # Mic testing without a phone, with the `console` command. Nothing is dialled.
    #   CARELINE_TEST_CALL=call:<call id>          a call the backend created (CARELINE_BACKEND=http)
    #   CARELINE_TEST_CALL=checkin:p_amaka         local mode (also family_alert:p_amaka)
    #   CARELINE_TEST_CALL=emergency:+2348000000005
    test_call = os.getenv("CARELINE_TEST_CALL", "")
    if not meta and test_call:
        kind, _, ref = test_call.partition(":")
        if kind == "call":
            meta = {"call_id": ref, "test_mode": True}
        elif kind == CallType.EMERGENCY.value:
            meta = {"call_type": kind, "caller_phone": ref, "test_mode": True}
        else:
            meta = {"call_type": kind, "patient_id": ref, "call_id": f"test_{kind}_{ref}", "test_mode": True}
    backend = make_backend(settings)
    await ctx.connect()

    session = AgentSession(llm=_realtime_model())
    outcome = {"value": "completed"}

    # Outbound calls arrive with a call id (backend-created); anything else is the emergency line.
    is_outbound = "call_id" in meta and meta.get("call_type") != CallType.EMERGENCY.value
    caller_phone = meta.get("caller_phone")
    try:
        if is_outbound:
            call = await backend.get_call_context(meta["call_id"], meta)
        else:
            caller = await ctx.wait_for_participant()
            caller_phone = caller.attributes.get("sip.phoneNumber") or caller_phone or None
            call = await backend.start_inbound(caller_phone)
    except Exception:
        if is_outbound:
            log.exception("could not load call %s", meta.get("call_id"))
            ctx.shutdown()
            return
        # The emergency line never hangs up on a caller because the backend is down: the agent
        # still talks to them, and the controller's fail-safe tells them to get to care / call 112.
        log.exception("backend unavailable for inbound call; continuing in fail-safe mode")
        call = CallContext(call_id=f"offline_{datetime.now(timezone.utc):%Y%m%d%H%M%S%f}",
                           call_type=CallType.EMERGENCY, direction="inbound")

    patient = call.patient
    if call.call_type == CallType.EMERGENCY:
        controller = CallController(backend, call.call_type, patient, caller_phone=caller_phone,
                                    call_id=call.call_id)
        instructions = emergency_instructions(patient)
        dial_to = None
    elif call.call_type == CallType.FAMILY_ALERT:
        contact = patient.emergency_contact
        controller = CallController(backend, call.call_type, patient, caller_phone=contact.phone,
                                    language=contact.language, call_id=call.call_id)
        instructions = family_alert_instructions(contact, patient, call.reason or "danger signs")
        dial_to = call.dial_to
    else:
        controller = CallController(backend, call.call_type, patient, caller_phone=patient.phone,
                                    call_id=call.call_id)
        instructions = checkin_instructions(patient)
        dial_to = call.dial_to

    async def _report() -> None:
        await controller.finish(_transcript(session), outcome["value"])

    ctx.add_shutdown_callback(_report)

    dialling = dial_to is not None and not meta.get("test_mode")
    agent = CareLineAgent(controller, instructions, on_red=_auto_family_call, greet_on_enter=not dialling)

    if not dialling:
        await session.start(agent=agent, room=ctx.room)
        return

    # Outbound: start the session, then ring the phone and wait for an answer.
    identity = f"phone-{controller.call_id}"
    started = asyncio.create_task(session.start(agent=agent, room=ctx.room))
    try:
        await ctx.api.sip.create_sip_participant(api.CreateSIPParticipantRequest(
            room_name=ctx.room.name,
            sip_trunk_id=settings.sip_outbound_trunk_id,
            sip_call_to=dial_to,
            participant_identity=identity,
            participant_name="CareLine call",
            wait_until_answered=True,
        ))
        await started
        await ctx.wait_for_participant(identity=identity)
        agent.greet()  # the phone has been answered: now say hello
    except api.TwirpError as e:
        status = e.metadata.get("sip_status_code", "") if e.metadata else ""
        outcome["value"] = "no_answer" if status in ("480", "486", "408", "487") else "failed"
        try:
            await backend.set_status(controller.call_id, outcome["value"], f"sip {status}")
        except Exception:
            log.exception("could not report call status")
        log.warning("outbound call to patient %s failed: %s %s", controller.patient_id, status, e.message)
        ctx.shutdown()


if __name__ == "__main__":
    cli.run_app(server)
