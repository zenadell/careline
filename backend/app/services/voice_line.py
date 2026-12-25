"""The backend's end of the private line to the voice agent on LiveKit's server (voice-agent/private_line.py is the other).

The agent needs our voice API, and this backend may be a laptop behind a home router. So nothing calls in: for the time of
one call both sides dial out to a LiveKit room of their own, and the agent asks there. Each line reaches the voice API of
its own call only, and nobody can enter it without a pass signed with our LiveKit secret.

The free LiveKit plan switches the agent off between calls, and it takes up to 20 seconds to wake up. So it is woken when a nurse opens
a patient, and sent ahead when the call is made. A call that somebody is waiting for rings at once, all the same: whoever picks up faster
than the agent hears music. A planned call, which nobody is waiting for, rings when the agent is ready to speak."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
import uuid
import zlib
from datetime import datetime, timedelta, timezone

import httpx

from ..config import get_settings
from ..models import Call

log = logging.getLogger("careline.voice_line")

AGENT, BACKEND, METHOD = "careline-agent", "careline-backend", "voice_api"
OPENS_WITHIN = 3.0  # seconds from the start of a call until its line exists. No line after that: there is nobody to wait for
RINGS_ANYWAY = 40.0  # a slow agent must not keep a call from ringing. On bad internet our own end once needed 26 s to dial in
COMES_BACK = 20.0  # it left: it may only have lost its connection
AT_MOST = 60 * 60.0
STAYS_AWAKE = 240.0  # measured on 25 December: after four minutes without a call it was still there in 2.3 s
WAKES_UP_IN = 28.0  # the website gives up on us after 30

_lines: dict[str, "Line"] = {}
_phone_rooms: dict[str, str] = {}  # call id -> room. Kept after the line is closed: a nurse may still be talking to her there
_at_once: set[uuid.UUID] = set()  # these calls do not wait for the agent
_awake_until = 0.0
_tasks: set[asyncio.Task] = set()


def pack(what: dict) -> str:
    return base64.b64encode(zlib.compress(json.dumps(what).encode())).decode()


def unpack(text: str) -> dict:
    return json.loads(zlib.decompress(base64.b64decode(text)))


def in_background(work) -> None:
    task = asyncio.create_task(work)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


class Line:
    def __init__(self, name: str, call_id: str = "") -> None:
        self.name, self.call_id = name, call_id  # no call id yet: somebody is ringing the emergency line
        self.ready, self.over, self.agent_here = asyncio.Event(), asyncio.Event(), asyncio.Event()
        self.talking = False  # she has picked up
        self._pieces: dict[str, dict[int, str]] = {}
        self._answers: dict[str, asyncio.Task] = {}

    async def run(self) -> None:
        try:
            async with asyncio.timeout(AT_MOST):
                while not self.over.is_set():
                    try:
                        await self._stay()
                    except Exception as e:
                        log.warning("private line %s: %s, dialling in again", self.name, e)
                        await asyncio.sleep(1)
        except TimeoutError:
            log.warning("private line %s was open for too long", self.name)
        finally:
            _lines.pop(self.name, None)
            if self.call_id:
                _at_once.discard(uuid.UUID(str(self.call_id)))
            await self._agent_is_gone()

    async def _agent_is_gone(self) -> None:
        """It was on this call, and now nobody can tell us any more how it ended. The clinic sees that at once, not after an hour. If the
        agent has said it already, or she never picked up, nothing changes."""
        if self.call_id and self.talking:
            try:
                await self._ours("POST", f"/api/voice/calls/{self.call_id}/complete", json.dumps(
                    {"summary": "The call broke off. Please call back.", "outcome": "failed"}))
            except Exception:
                log.exception("could not close call %s", self.call_id)

    async def _stay(self) -> None:
        from livekit import api, rtc

        s = get_settings()
        room, lost = rtc.Room(), asyncio.Event()
        room.on("disconnected", lambda *_: lost.set())
        room.on("participant_connected", lambda p: self.agent_here.set())
        room.on("participant_disconnected", lambda p: self._agent_left())
        token = (api.AccessToken(s.livekit_api_key, s.livekit_api_secret).with_identity(BACKEND)
                 .with_grants(api.VideoGrants(room_join=True, room=self.name, can_publish=False))
                 .with_ttl(timedelta(hours=1)).to_jwt())
        await room.connect(s.livekit_url, token, rtc.RoomOptions(auto_subscribe=False, connect_timeout=15.0))
        try:
            room.local_participant.register_rpc_method(METHOD, self.answer)
            if room.remote_participants:
                self.agent_here.set()
            elif self.talking:
                self._agent_left()  # while we were away ourselves
            waits = [asyncio.create_task(e.wait()) for e in (lost, self.over)]
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            for w in waits:
                w.cancel()
        finally:
            await room.disconnect()

    def _agent_left(self) -> None:
        self.agent_here.clear()

        async def for_good() -> None:
            await asyncio.sleep(COMES_BACK)
            if not self.agent_here.is_set():
                self.over.set()
        in_background(for_good())

    async def answer(self, data) -> str:
        """One question from the agent, in one or more pieces. On a bad line it may ask the same one again: then it gets the
        same answer, and nothing is written twice."""
        if data.caller_identity != AGENT:
            raise PermissionError("only the voice agent may ask")
        part = json.loads(data.payload)
        number, pieces = part["number"], self._pieces.setdefault(part["number"], {})
        pieces[part["piece"]] = part["data"]
        if len(pieces) < part["of"]:
            return ""
        if number not in self._answers:
            self._answers[number] = asyncio.create_task(self._ask(unpack("".join(pieces[i] for i in sorted(pieces)))))
        return await asyncio.shield(self._answers[number])

    @staticmethod
    async def _ours(method: str, path: str, body: str) -> httpx.Response:
        """Our own API, without a network in between."""
        from ..main import app

        inside = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=inside, base_url="https://careline.internal") as http:
            return await http.request(method, path, content=body or None, headers={
                "content-type": "application/json", "authorization": f"Bearer {get_settings().voice_service_token}"})

    async def _ask(self, question: dict) -> str:
        path = question["path"]
        own = rf"/api/voice/calls/{self.call_id}/(context|status|symptoms|location|help|family|complete|log)" if self.call_id else \
            "/api/voice/calls/inbound"
        if not re.fullmatch(own, path):
            return pack({"status": 403, "body": '{"detail": "This line is for one call only"}'})
        r = await self._ours(question["method"], path, question["body"])
        if r.is_success and path.endswith("/inbound"):
            self.call_id, self.talking = r.json()["call_id"], True
            _phone_rooms[self.call_id] = self.name.removeprefix("careline-line-")
        if r.is_success and path.endswith("/status"):
            self.talking = json.loads(question["body"]).get("status") == "in_progress"
        if r.is_success and path.endswith("/context"):
            self.ready.set()
        return pack({"status": r.status_code, "body": r.text})


def open_line(key: str, call_id: str = "") -> Line:
    """Safe to call twice. Returns at once: the line is dialled in the background."""
    name = f"careline-line-{key}"
    if name not in _lines:
        _lines[name] = line = Line(name, call_id)
        in_background(line.run())
    return _lines[name]


def room_of_a_phone_call(call_id: str) -> str:
    """The room of a call to the CareLine number. "" if this call is not one."""
    return _phone_rooms.get(call_id, "")


async def back_into_running_calls() -> None:
    """This backend was started again, and there may be calls going on: their agents still have to tell what they hear and how it ended.
    On 24 December, 18:56, Chinedu's call was left open like that. Of a call whose agent has gone too, the clinic is told that it broke off."""
    from livekit import api

    s = get_settings()
    if not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
        return
    try:
        async with asyncio.timeout(20), api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            rooms = (await lk.room.list_rooms(api.ListRoomsRequest())).rooms
    except Exception as e:
        return log.warning("could not look for running calls: %s", e)
    for room in rooms:
        if (its := re.fullmatch(r"careline-line-([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})", room.name)) and room.name not in _lines:
            if not (await Line._ours("GET", f"/api/voice/calls/{its[1]}/context", "")).is_success:
                continue  # it is over, or it is a call of another backend with the same LiveKit account: the laptop's, or the live one's
            line = open_line(its[1], its[1])
            line.talking = True
            log.info("back on the line of call %s", its[1])


async def wake() -> float | None:
    """Wakes the agent on LiveKit's server, so that the next call is answered at once. The seconds it took, or None.
    LiveKit is asked whether it came: on bad internet, dialling in to see for ourselves takes longer than waking it."""
    from livekit import api

    s, name, now = get_settings(), f"careline-wake-{uuid.uuid4()}", asyncio.get_running_loop().time
    started = now()
    try:
        async with asyncio.timeout(WAKES_UP_IN), api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            await lk.room.create_room(api.CreateRoomRequest(name=name, empty_timeout=60, departure_timeout=30, agents=[
                api.RoomAgentDispatch(agent_name=s.voice_server_agent_name, metadata=json.dumps({"wake": True}))]))
            while not any(job.state.started_at for sent in await lk.agent_dispatch.list_dispatch(name) for job in sent.state.jobs):
                await asyncio.sleep(1)
            return now() - started
    except TimeoutError:
        return None


def expect_a_call() -> None:
    """A nurse has opened a patient, and may let the AI call her in a moment."""
    global _awake_until
    now = time.monotonic()
    if now < _awake_until or _lines:  # it is awake, or on a call
        return
    _awake_until = now + STAYS_AWAKE

    async def up() -> None:
        global _awake_until
        try:
            took = await wake()
        except Exception as e:
            took = None
            log.info("could not wake the voice agent: %s", e)
        if took is None:
            _awake_until = 0.0  # the next one who opens a patient tries again
    in_background(up())


def ring_at_once(call_id: uuid.UUID) -> None:
    """A nurse has just pressed the button, or she is on the line and waits for her family. On 25 December it took a minute until somebody
    picked up, and nobody knew if anything was happening."""
    _at_once.add(call_id)


def may_ring(call: Call, agent_place: str) -> bool:
    """A planned call starts to ring when the agent is ready to speak, so she never picks up to silence."""
    if agent_place != "server" or call.id in _at_once:
        return True
    line = _lines.get(f"careline-line-{call.id}")
    waited = (datetime.now(timezone.utc) - call.created_at).total_seconds()
    return waited > (RINGS_ANYWAY if line else OPENS_WITHIN) or bool(line and line.ready.is_set())


def close(call: Call) -> None:
    """She did not pick up, or declined: the agent stops waiting for her."""
    if line := _lines.get(f"careline-line-{call.id}"):
        line.over.set()
        in_background(end_room(f"careline-web-{call.id}"))


async def end_room(name: str) -> None:
    from livekit import api

    s = get_settings()
    try:
        async with api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            await lk.room.delete_room(api.DeleteRoomRequest(room=name))
    except Exception as e:  # it was already gone, or closes by itself after three minutes
        log.info("could not close %s: %s", name, e)
