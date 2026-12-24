"""A private line to our backend, for when the voice agent runs on LiveKit's server and the backend has no public address.

Nothing on the backend's side has to be opened to the internet. For the time of one call both sides dial OUT, to a LiveKit
room of their own that nobody else can enter, and the agent asks its questions there. It carries the same requests as HTTP
does (contracts/CONTRACT.md, sections 2 and 3), so the rest of the agent does not know the difference.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import uuid
import zlib

import httpx
from livekit import api, rtc

log = logging.getLogger("careline.line")

AGENT, BACKEND, METHOD = "careline-agent", "careline-backend", "voice_api"
PIECE = 12_000  # LiveKit carries at most 15 KB in one go; a long conversation is more
AGAIN = 0.5  # seconds


def line_of(room: str) -> str:
    """For a call that the backend has not made: both sides know the name of its room."""
    return f"careline-line-{room}"


def pack(what: dict) -> str:
    return base64.b64encode(zlib.compress(json.dumps(what).encode())).decode()


def unpack(text: str) -> dict:
    return json.loads(zlib.decompress(base64.b64decode(text)))


class PrivateLine(httpx.AsyncBaseTransport):
    def __init__(self, name: str) -> None:
        self.name = name
        self.room = rtc.Room()
        self._joining = asyncio.Lock()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        patience = (request.extensions.get("timeout") or {}).get("read") or 8.0
        until = asyncio.get_running_loop().time() + patience
        question = pack({"method": request.method, "path": request.url.raw_path.decode(),
                         "body": (await request.aread()).decode()})
        pieces = [question[i:i + PIECE] for i in range(0, len(question), PIECE)]
        number, answer = uuid.uuid4().hex, ""  # asked twice on a bad line, it is still the same question
        try:
            for i, piece in enumerate(pieces):
                answer = await self._ask({"number": number, "piece": i, "of": len(pieces), "data": piece}, until)
        except (rtc.RpcError, rtc.ConnectError, TimeoutError) as e:
            raise httpx.ConnectError(f"the backend does not answer on the private line: {e}", request=request) from e
        told = unpack(answer)
        return httpx.Response(told["status"], text=told["body"], headers={"content-type": "application/json"}, request=request)

    async def _ask(self, piece: dict, until: float) -> str:
        now = asyncio.get_running_loop().time
        while True:
            try:
                await self._join(until - now())
                return await self.room.local_participant.perform_rpc(
                    destination_identity=BACKEND, method=METHOD, payload=json.dumps(piece),
                    response_timeout=8.0, max_round_trip_latency=4.0)
            except (rtc.RpcError, rtc.ConnectError, TimeoutError) as e:
                if now() + AGAIN >= until:
                    raise
                log.info("private line: %s, asking again", e)
                await asyncio.sleep(AGAIN)

    async def _join(self, patience: float) -> None:
        async with self._joining:
            if self.room.isconnected():
                return
            token = (api.AccessToken().with_identity(AGENT)
                     .with_grants(api.VideoGrants(room_join=True, room=self.name, can_publish=False)).to_jwt())
            await asyncio.wait_for(self.room.connect(os.environ["LIVEKIT_URL"], token, rtc.RoomOptions(auto_subscribe=False, connect_timeout=15.0)),
                                   max(0.1, patience))

    async def aclose(self) -> None:
        await self.room.disconnect()
