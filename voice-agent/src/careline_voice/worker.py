"""LiveKit worker: runs every CareLine phone call.

    uv run python -m careline_voice.worker dev       # local development
    uv run python -m careline_voice.worker console   # talk to it with your mic, no phone needed
    uv run python -m careline_voice.worker start     # production (LiveKit's server runs this: Dockerfile)

Outbound calls (check-in, family alert) arrive as explicit dispatches with JSON
metadata. So does a call that a mother starts in her app. Inbound calls to the CareLine
number arrive through a LiveKit SIP dispatch rule (setup_phone.py), and are treated as the emergency line.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
import logging
import os

from google.genai import types
from livekit import api, rtc
from livekit.agents import AgentServer, AgentSession, CloseReason, JobContext, cli, inference, room_io
from livekit.agents import worker as livekit_worker
from livekit.agents.voice import speech_handle
from livekit.plugins import google
from livekit.plugins.google.realtime import realtime_api

from .agent import CareLineAgent
from .backend import LocalBackend
from .call_flow import CallFlow, until_she_can_hear
from .call_log import CallLog
from .config import AGENT_NAME, Settings, make_backend
from .controller import CallController
from .private_line import line_of
from .prompts import checkin_instructions, emergency_instructions, family_alert_instructions
from .schema import CallContext, CallType
from .setup_phone import OUT_NAME
from .sounds import ClinicSound, SmallSounds
from .steady_voice import SteadyVoice

log = logging.getLogger("careline.worker")
settings = Settings()
# LiveKit's default is to quit after 16 failed tries, so a laptop that slept or lost Wi-Fi for a few minutes
# came back with nobody to answer the phone. It tries every 10 seconds, so this keeps trying for a day.
KEEP_TRYING = 24 * 60 * 6
# And it hangs up its own line to LiveKit when one answer takes more than 2 seconds. On a slow connection that was every few
# seconds, and a mother who picked up in between had to wait. A line that is really dead is still noticed.
livekit_worker.WORKER_PONG_TIMEOUT = 8.0
# She finishes her sentence when she is told to stop (steady_voice.py). LiveKit must not lose patience before that.
speech_handle.INTERRUPTION_TIMEOUT = 15.0
NURSE = "clinic-nurse"  # backend/app/services/webcall.py
WAITS_FOR_HER, NOT_ANSWERED = 90.0, "not answered"  # seconds. If she picks up later than that, a new one is sent
# Light enough for a village network, and still a clear voice. RED sends each piece twice, so a lost one is not missed.
HER_VOICE = room_io.RoomOptions(audio_output=room_io.AudioOutputOptions(track_publish_options=rtc.TrackPublishOptions(
    source=rtc.TrackSource.SOURCE_MICROPHONE, audio_encoding={"max_bitrate": 24_000}, red=True, dtx=True)))

# Keep warm processes ready: a mother who picks up must not wait in silence while Python starts.
server = AgentServer(
    num_idle_processes=int(os.getenv("CARELINE_WARM_CALLS", "2")),
    max_retry=KEEP_TRYING,
    shutdown_process_timeout=90.0,  # the report of a call must reach the nurse, also over a bad line
)


# Google can ask for a tool in the middle of the sentence that announces it. LiveKit then ends that sentence as soon as what has
# arrived of it is played, and on slow internet she said "Let me put", and seconds later "that down for you". Google tells us
# when the sentence is complete, so it only has to wait for that a little longer.
if hasattr(realtime_api, "_TOOL_CALL_PLAYOUT_MARGIN"):
    realtime_api._TOOL_CALL_PLAYOUT_MARGIN = 3.0


def _realtime_model() -> google.realtime.RealtimeModel:
    # Thinking: see config.py. If the AI still does not call a tool, the code saves what she said (notes.py).
    # Turn taking: a cough, a TV or a stage crowd must not cut the AI off (LOW start sensitivity), and a mother
    # who stops to think must not be spoken over (900 ms of silence ends her turn: on a real call, 10 of her 22 pauses
    # inside a sentence were 0.6 to 0.9 s long, and only 2 were longer).
    # temperature: 0.6 ran for dozens of calls without a fault. The first call without it got stuck repeating itself.
    return google.realtime.RealtimeModel(
        model=settings.gemini_live_model, voice=settings.voice, temperature=0.6, language="en-NG",
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel(settings.thinking.upper())),
        realtime_input_config=types.RealtimeInputConfig(automatic_activity_detection=types.AutomaticActivityDetection(
            start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
            prefix_padding_ms=100, silence_duration_ms=900)))


async def outbound_trunk(lk: api.LiveKitAPI) -> str:
    """The phone line that `careline-phone setup` has made, found by its name: on LiveKit's server nothing has to be set for it."""
    trunks = (await lk.sip.list_outbound_trunk(api.ListSIPOutboundTrunkRequest())).items
    return next((t.sip_trunk_id for t in trunks if t.name == OUT_NAME), "")


async def _auto_family_call(controller: CallController) -> None:
    """Local mode stand-in for the backend: ring the emergency contact when she cannot go by herself."""
    if not (isinstance(controller.backend, LocalBackend) and settings.auto_family_call):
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
    if meta.get("wake"):  # "Wake her up" in the admin portal: nobody is called, and the AI is not connected
        await ctx.connect()
        await asyncio.sleep(2)  # the backend sees that somebody came
        return ctx.shutdown("awake")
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
    # Internet test call: the "phone" is a browser that has already joined this room. Nothing is dialled.
    web = bool(meta.get("web"))
    # The backend has no public address: it waits for our questions on a private line of this name (private_line.py).
    line = meta.get("line", "")
    if meta.get("phone"):  # somebody rings the CareLine number, and this runs on LiveKit's server: the backend sees the new room
        line = line_of(ctx.job.room.name)  # and dials in under the same name (backend/app/services/reception.py)
    backend = make_backend(settings, line)

    # The model decides whose turn it is. The local voice detector only tells our own code, precisely, when
    # someone is speaking, so silences and reply times are real (see call_flow.py and call_log.py).
    model = _realtime_model()
    session = AgentSession(llm=model, vad=inference.VAD(model="silero"), user_away_timeout=None)
    outcome = {"value": "completed"}

    @session.on("close")
    def _on_close(ev) -> None:
        if ev.reason == CloseReason.ERROR and controller.call_type == CallType.FAMILY_ALERT:
            outcome["value"] = "failed"  # the AI died: nobody knows if the family understood (check-ins check this too)
        ctx.shutdown()  # the caller hung up: send the report now, do not wait for the room to expire

    async def _answered(call_id: str) -> None:
        try:
            await backend.set_status(call_id, "in_progress")
        except Exception:
            log.exception("could not report call status")

    # The backend has made this call: one of ours, or she pressed the button in her app. Anything else rings the emergency line.
    is_known = "call_id" in meta
    caller_phone = meta.get("caller_phone")
    try:
        if is_known:
            call = await backend.get_call_context(meta["call_id"], meta)
        elif web:
            call = await backend.start_inbound(caller_phone)
        else:
            await ctx.connect()
            caller = await ctx.wait_for_participant()
            caller_phone = caller.attributes.get("sip.phoneNumber") or caller_phone or None
            call = await backend.start_inbound(caller_phone)
    except Exception:
        if is_known and meta.get("call_type") != CallType.EMERGENCY.value:
            log.exception("could not load call %s", meta.get("call_id"))
            ctx.shutdown()
            return
        # The emergency line never hangs up on a caller because the backend is down: the agent
        # still talks to them, and the controller's fail-safe tells them to get to a hospital with whoever is near them.
        log.exception("backend unavailable for inbound call; continuing in fail-safe mode")
        call = CallContext(call_id=meta.get("call_id") or f"offline_{datetime.now(timezone.utc):%Y%m%d%H%M%S%f}",
                           call_type=CallType.EMERGENCY, direction="inbound")

    voice = call.voice or settings.voice
    model.update_options(voice=voice)
    patient = call.patient
    if call.call_type == CallType.EMERGENCY:
        controller = CallController(backend, call.call_type, patient, caller_phone=caller_phone or (patient.phone if patient else None),
                                    call_id=call.call_id)
        instructions = emergency_instructions(patient)
        dial_to = None
    elif call.call_type == CallType.FAMILY_ALERT:
        contact = patient.emergency_contact
        controller = CallController(backend, call.call_type, patient, caller_phone=contact.phone,
                                    language=contact.language, call_id=call.call_id)
        instructions = family_alert_instructions(contact, patient, call.reason or "danger signs", signs=call.danger_signs,
                                                 go_to=call.go_to, she_is_at=call.she_is_at)
        dial_to = call.dial_to
    else:
        controller = CallController(backend, call.call_type, patient, caller_phone=patient.phone,
                                    call_id=call.call_id, told_earlier=call.told_earlier)
        instructions = checkin_instructions(patient, told=call.told_earlier if call.reason else None, jokes=call.jokes)
        dial_to = call.dial_to

    call_log = CallLog(controller, settings.out_dir / "calls" if settings.call_logs else None)
    call_log.attach(session)
    small_sounds = SmallSounds(controller, voice, human=call.small_sounds)

    def _replace_ai(first_words: str) -> None:
        if not flow.has_been_heard:  # not even one sound of hello: the voice may be the reason
            model.update_options(voice=settings.spare_voice)
            small_sounds.clips.clear()  # they are in the other voice
            call_log.add("nudge", f"nothing was heard yet: using the spare voice, {settings.spare_voice}")
        elif clinic_sound and (cough := small_sounds.cough()):
            clinic_sound.play_soon(cough, after=(flow.voice.left() if flow.voice else 0) + 0.5)
            call_log.add("sound", "coughs, while a fresh AI takes over")
        session.update_agent(session.current_agent.taking_over(call_log.conversation(), first_words))

    flow = CallFlow(session, controller, ctx.delete_room, on_event=call_log.add, replace_ai=_replace_ai,
                    drop_reply=lambda: session.current_agent.drop_reply(),
                    connected=lambda: session.current_agent.connected(),
                    sign_of_life=lambda: session.current_agent.sign_of_life(),
                    tell_now=lambda text: session.current_agent.tell_now(text), leave=lambda: ctx.shutdown("a nurse talks to her"))
    session.on("error", flow.on_error)

    async def _tell_who_it_is() -> None:
        who = "A nurse"
        try:  # her name is never in the room, only the backend knows it
            h = await asyncio.wait_for(backend.submit_help(controller.call_id, None), 2.5)
            who = f"{h.nurse_name or who} from {h.nurse_at}" if h.nurse_at else h.nurse_name or who
        except Exception:
            log.exception("could not ask who the nurse is")
        if any(p.identity == NURSE for p in ctx.room.remote_participants.values()):
            flow.nurse_is_here(who)

    def _somebody_joins(p: rtc.RemoteParticipant) -> None:
        if p.identity == NURSE and call.call_type != CallType.FAMILY_ALERT:
            jobs.append(asyncio.create_task(_tell_who_it_is()))

    def _somebody_leaves(p: rtc.RemoteParticipant) -> None:
        if p.identity == NURSE:
            flow.nurse_is_gone()

    jobs: list[asyncio.Task] = []
    ctx.room.on("participant_connected", _somebody_joins)
    ctx.room.on("participant_disconnected", _somebody_leaves)

    clinic_sound = ClinicSound(controller, call.clinic_sounds) if settings.background_sound and not ctx.is_fake_job() else None

    async def _connect() -> None:
        await ctx.connect()
        if clinic_sound:
            clinic_sound.start(ctx.room, session)
            ctx.add_shutdown_callback(clinic_sound.stop)

    async def _report() -> None:
        if outcome["value"] == NOT_ANSWERED:
            return await backend.aclose()  # the backend knows when it has rung long enough
        await controller.save_notes()  # she hung up before the AI handed over what she had said
        await controller.finish(call_log.transcript(), outcome["value"])
        call_log.close()
        if line and call_log.path:
            try:  # this server forgets everything after the call
                await backend.save_log(controller.call_id, {
                    f.name: f.read_text() for f in (call_log.path, call_log.path.with_suffix(".json"))})
            except Exception:
                log.exception("could not send the call log")
        await backend.aclose()

    ctx.add_shutdown_callback(_report)

    async def _say_hello() -> None:
        if not await until_she_can_hear(session):
            call_log.add("problem", "the caller was not connected to our sound after 20 seconds")
        try:
            session.current_agent.greet()
            flow.told_to_greet()
        except RuntimeError:
            log.info("the caller has already hung up")

    dialling = dial_to is not None and not meta.get("test_mode") and not web
    agent = CareLineAgent(controller, instructions, on_family_call=_auto_family_call, greet_on_enter=False,
                          on_sound=flow.on_sound, on_event=call_log.add,
                          on_slip=flow.on_slip, on_stuck_voice=flow.on_stuck_voice, small_sounds=small_sounds)

    def _next_sentence_is_late(waiting: bool) -> None:
        if waiting:
            call_log.add("sound", "types until her next sentence is here (slow internet)")
        if clinic_sound:
            clinic_sound.cover(waiting)

    def _one_moment(saying: str) -> list:
        words = small_sounds.one_moment(saying)
        if words:
            call_log.add("sound", 'says "One moment", from a recording (slow internet)')
        return words

    async def _start() -> None:
        flow.not_listening_yet()
        # session_host: LiveKit's debugger. It would send every event of the call, also what is written down about her, to
        # the caller's own phone, all the time.
        await session.start(agent=agent, room=ctx.room, room_options=HER_VOICE, session_host=False)
        flow.voice = call_log.voice = voice_out = SteadyVoice.put_on(session)
        if voice_out:
            voice_out.on_waiting = _next_sentence_is_late
            voice_out.one_moment = _one_moment

    if web:  # the browser is already waiting: join the room and connect the AI at the same time
        async def _joined() -> None:
            await _connect()
            await ctx.wait_for_participant()

        if line:  # on the server she is sent ahead, while the phone still rings: it takes her up to 20 seconds to wake up
            outcome["value"] = NOT_ANSWERED
            await ctx.connect()
            try:
                await asyncio.wait_for(ctx.wait_for_participant(), WAITS_FOR_HER)
            except (TimeoutError, RuntimeError):  # it rang long enough, or she declined and the backend closed the room
                return ctx.shutdown("nobody picked up")
            outcome["value"] = "completed"
            call_log.starts_now()
        await asyncio.gather(_start(), _joined())  # the AI is connected now, and not before: every connection counts
        await asyncio.gather(_say_hello(), *([_answered(controller.call_id)] if is_known else []))
        return
    await _connect()
    if not dialling:
        await _start()
        await _say_hello()
        return

    # Outbound: start the session, then ring the phone and wait for an answer.
    identity = f"phone-{controller.call_id}"
    trunk = settings.sip_outbound_trunk_id or await outbound_trunk(ctx.api)
    started = asyncio.create_task(_start())
    try:
        await ctx.api.sip.create_sip_participant(api.CreateSIPParticipantRequest(
            room_name=ctx.room.name,
            sip_trunk_id=trunk,
            sip_call_to=dial_to,
            participant_identity=identity,
            participant_name="CareLine call",
            wait_until_answered=True,
        ))
        await started
        await ctx.wait_for_participant(identity=identity)
        await asyncio.gather(_say_hello(), _answered(controller.call_id))  # the phone has been answered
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
