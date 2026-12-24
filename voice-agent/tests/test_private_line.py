"""Her end of the private line to a backend that has no public address. The backend's end is tested in backend/tests."""

import asyncio
import json

import httpx
import pytest
from livekit import rtc

from careline_voice import private_line
from careline_voice.backend import HttpBackend
from careline_voice.config import make_backend
from careline_voice.private_line import PrivateLine, pack, unpack
from careline_voice.schema import CallReport


class Backend:
    """The other end. `bad` attempts fail first, as on a bad line."""

    def __init__(self, bad: int = 0, reply=None) -> None:
        self.bad, self.reply, self.asked, self.numbers, self.pieces = bad, reply or (200, {"ok": True}), [], [], {}

    async def perform_rpc(self, *, destination_identity, method, payload, response_timeout, max_round_trip_latency):
        assert (destination_identity, method) == ("careline-backend", "voice_api") and len(payload) < 15_000
        part = json.loads(payload)
        self.numbers.append(part["number"])
        if self.bad:
            self.bad -= 1
            raise rtc.RpcError(1501, "Connection timeout")
        pieces = self.pieces.setdefault(part["number"], {})
        pieces[part["piece"]] = part["data"]
        if len(pieces) < part["of"]:
            return ""
        self.asked.append(unpack("".join(pieces[i] for i in range(part["of"]))))
        return pack({"status": self.reply[0], "body": json.dumps(self.reply[1])})


@pytest.fixture
def line(monkeypatch):
    monkeypatch.setattr(private_line, "AGAIN", 0.01)

    def make(backend: Backend) -> HttpBackend:
        t = PrivateLine("careline-line-1")

        async def joined(patience):
            pass
        t._join = joined
        t.room = type("Room", (), {"local_participant": backend})()
        return HttpBackend("http://careline", transport=t)
    return make


async def test_the_same_requests_as_over_http(line):
    b = Backend(reply=(200, {"call_id": "c1", "call_type": "emergency", "direction": "inbound", "patient": None}))
    call = await line(b).get_call_context("c1", {})
    assert call.call_id == "c1" and call.jokes and call.clinic_sounds  # a backend that does not send these yet
    assert b.asked == [{"method": "GET", "path": "/api/voice/calls/c1/context", "body": ""}]


async def test_a_bad_line_is_asked_again_with_the_same_number(line):
    b = Backend(bad=3)
    await line(b).set_status("c1", "in_progress")
    assert len(b.numbers) == 4 and len(set(b.numbers)) == 1 and len(b.asked) == 1


async def test_a_long_conversation_goes_over_in_pieces(line):
    b, talk = Backend(), [{"role": "user", "text": f"{i} {hash(str(i))}", "at": ""} for i in range(2_000)]
    await line(b).complete_call(CallReport(call_id="c1", call_type="checkin", summary="Fine", transcript=talk))
    assert len(b.numbers) > 1 and json.loads(b.asked[0]["body"])["transcript"] == talk


async def test_a_dead_line_is_like_a_backend_that_cannot_be_reached(line):
    client = line(Backend(bad=10_000))
    with pytest.raises(httpx.ConnectError):
        await asyncio.wait_for(client._client.get("/api/voice/calls/c1/context", timeout=0.1), 2)
    with pytest.raises(httpx.HTTPStatusError):  # the backend answered, and refused
        await line(Backend(reply=(403, {}))).set_status("c1", "in_progress")


async def test_a_slow_laptop_gets_time_to_dial_in():
    """The phone is still ringing. During the call nobody can wait that long."""
    seen = []

    class Seen(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            seen.append(request.extensions["timeout"]["read"])
            return httpx.Response(200, json={"call_id": "c1", "call_type": "checkin"})
    client = make_backend(line="careline-line-1")
    client._client._transport = Seen()
    await client.get_call_context("c1", {})
    await client.set_status("c1", "in_progress")
    assert seen == [100, 8]


async def test_only_a_call_that_names_a_line_uses_one():
    assert isinstance(make_backend(line="careline-line-1")._client._transport, PrivateLine)
    assert not isinstance(getattr(getattr(make_backend(), "_client", None), "_transport", None), PrivateLine)
