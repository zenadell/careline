"""The line that calls out: made once, changed afterwards, and it never touches who answers calls to CareLine."""

from types import SimpleNamespace

import pytest

from careline_voice import setup_phone


class LiveKit:
    def __init__(self, trunks=(), error=None):
        self.did, self.trunks, self.error = [], list(trunks), error
        self.sip = self.room = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def list_outbound_trunk(self, _):
        return SimpleNamespace(items=self.trunks)

    async def create_outbound_trunk(self, r):
        self.did.append(("create", r.trunk.address, list(r.trunk.numbers), r.trunk.auth_username))

    async def update_outbound_trunk_fields(self, trunk_id, **f):
        self.did.append(("update", trunk_id, f["numbers"]))

    async def create_sip_participant(self, r):
        self.did.append(("ring", r.sip_trunk_id, r.sip_call_to))
        if self.error:
            raise self.error

    async def delete_room(self, r):
        self.did.append(("close", r.room))


OURS = SimpleNamespace(name=setup_phone.OUT_NAME, sip_trunk_id="ST_1")


@pytest.fixture
def lk(monkeypatch):
    for k, v in {"SIP_TERMINATION_URI": "sip.example.com", "SIP_USERNAME": "123456", "SIP_PASSWORD": "x"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SIP_CALLER", raising=False)

    def use(**kw):
        it = LiveKit(**kw)
        monkeypatch.setattr(setup_phone, "_lk", lambda: it)
        return it
    return use


async def test_an_account_that_only_calls_out(lk, monkeypatch):
    first = lk()
    await setup_phone.outgoing()
    assert first.did == [("create", "sip.example.com", ["123456"], "123456")]
    monkeypatch.setenv("SIP_CALLER", "+14155550123")
    again = lk(trunks=[OURS])
    await setup_phone.outgoing()
    assert again.did == [("update", "ST_1", ["+14155550123"])]


@pytest.mark.parametrize("sip, reached", [(None, True), ("486", True), ("480", True), ("403", False), ("402", False), ("401", False)])
async def test_a_ring_says_whether_the_line_reaches_the_phone(lk, monkeypatch, capsys, sip, reached):
    from livekit import api

    async def at_once(_):
        return None
    monkeypatch.setattr(setup_phone.asyncio, "sleep", at_once)
    it = lk(trunks=[OURS], error=api.TwirpError("unavailable", "no", status=503, metadata={"sip_status_code": sip}) if sip else None)
    assert await setup_phone.ring("+234 803 123 4567") is reached
    assert it.did == [("ring", "ST_1", "+2348031234567"), ("close", "careline-ring-test")]
    assert ("no credit left" in capsys.readouterr().out) is (sip == "402")


async def test_without_a_line_nothing_rings(lk):
    it = lk()
    with pytest.raises(SystemExit):
        await setup_phone.ring("+2348031234567")
    assert it.did == []
