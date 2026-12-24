"""Connect a phone number to CareLine in one command.

Creates (or reuses, by name) in your LiveKit project:
  * an outbound SIP trunk: how CareLine rings mothers and their families,
  * an inbound SIP trunk for the CareLine number, and
  * a dispatch rule that sends every call to that number to the voice agent (the emergency line).

Works with any SIP provider LiveKit supports (Twilio, Plivo, Telnyx, ...). Reads from .env:
  LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
  CARELINE_PHONE_NUMBER    the number you bought, E.164 (+1415...)
  SIP_TERMINATION_URI      provider's SIP address for outgoing calls (Twilio: <name>.pstn.twilio.com)
  SIP_USERNAME, SIP_PASSWORD   the credential list you attached to that trunk at the provider

Usage:  uv run careline-phone setup             calls are answered on LiveKit's server
        uv run careline-phone setup --here      calls are answered by the voice agent on this computer
        uv run careline-phone setup --incoming   a number rented from LiveKit itself: it only receives calls and needs no provider
        uv run careline-phone status
Run it again after changing the number or the place: it changes what is there.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from dotenv import load_dotenv
from livekit import api

from .config import AGENT_NAME

OUT_NAME = "careline-outbound"
IN_NAME = "careline-inbound"
RULE_NAME = "careline-emergency-line"
ROOMS = "careline-emergency-"  # the backend looks for rooms with this name (backend/app/services/reception.py)
SERVER = os.getenv("CARELINE_SERVER_AGENT_NAME", "careline-server")


def _need(*names: str) -> dict[str, str]:
    missing = [n for n in names if not os.getenv(n)]
    if missing:
        sys.exit("Missing in .env: " + ", ".join(missing))
    return {n: os.environ[n] for n in names}


def _lk() -> api.LiveKitAPI:
    v = _need("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
    return api.LiveKitAPI(v["LIVEKIT_URL"], v["LIVEKIT_API_KEY"], v["LIVEKIT_API_SECRET"])


async def _answer_with(lk: api.LiveKitAPI, trunk_ids: list[str], here: bool) -> tuple[str, str]:
    """The rule: every call to the number gets its own room, and this agent in it."""
    for old in (await lk.sip.list_dispatch_rule(api.ListSIPDispatchRuleRequest())).items:
        if old.name == RULE_NAME:
            await lk.sip.delete_dispatch_rule(api.DeleteSIPDispatchRuleRequest(sip_dispatch_rule_id=old.sip_dispatch_rule_id))
    agent = api.RoomAgentDispatch(agent_name=AGENT_NAME) if here else \
        api.RoomAgentDispatch(agent_name=SERVER, metadata=json.dumps({"phone": True}))
    rule = await lk.sip.create_dispatch_rule(api.CreateSIPDispatchRuleRequest(
        name=RULE_NAME, trunk_ids=trunk_ids,
        rule=api.SIPDispatchRule(dispatch_rule_individual=api.SIPDispatchRuleIndividual(room_prefix=ROOMS)),
        room_config=api.RoomConfiguration(agents=[agent])))
    return rule.sip_dispatch_rule_id, agent.agent_name


async def incoming(here: bool = False) -> None:
    """A number rented from LiveKit has no trunk of ours. It is given the rule by its own id."""
    async with _lk() as lk:
        rule, agent = await _answer_with(lk, [], here)
    print(f"calls will be answered by agent '{agent}'. Two things are left:\n"
          f"1. lk number list, then: lk number update --id <the number's id> --sip-dispatch-rule-id {rule}\n"
          "2. In the backend's settings: CARELINE_TELEPHONY=incoming and CARELINE_PHONE_NUMBER=<the number>")


async def setup(here: bool = False) -> None:
    v = _need("CARELINE_PHONE_NUMBER", "SIP_TERMINATION_URI", "SIP_USERNAME", "SIP_PASSWORD")
    number = v["CARELINE_PHONE_NUMBER"].replace(" ", "")
    if not number.startswith("+"):
        sys.exit("CARELINE_PHONE_NUMBER must be in +<country><number> form, e.g. +14155550123")
    async with _lk() as lk:
        outs = (await lk.sip.list_outbound_trunk(api.ListSIPOutboundTrunkRequest())).items
        out = next((t for t in outs if t.name == OUT_NAME), None)
        if out is None:
            out = await lk.sip.create_outbound_trunk(api.CreateSIPOutboundTrunkRequest(trunk=api.SIPOutboundTrunkInfo(
                name=OUT_NAME, address=v["SIP_TERMINATION_URI"], numbers=[number],
                auth_username=v["SIP_USERNAME"], auth_password=v["SIP_PASSWORD"])))
            print("created outbound trunk")
        else:
            await lk.sip.update_outbound_trunk_fields(out.sip_trunk_id, address=v["SIP_TERMINATION_URI"], numbers=[number],
                                                      auth_username=v["SIP_USERNAME"], auth_password=v["SIP_PASSWORD"])
            print("updated outbound trunk")

        ins = (await lk.sip.list_inbound_trunk(api.ListSIPInboundTrunkRequest())).items
        inbound = next((t for t in ins if t.name == IN_NAME), None)
        if inbound is None:
            inbound = await lk.sip.create_inbound_trunk(api.CreateSIPInboundTrunkRequest(trunk=api.SIPInboundTrunkInfo(
                name=IN_NAME, numbers=[number], krisp_enabled=True)))
            print("created inbound trunk")
        else:
            await lk.sip.update_inbound_trunk_fields(inbound.sip_trunk_id, numbers=[number])
            print("updated inbound trunk")

        _, agent = await _answer_with(lk, [inbound.sip_trunk_id], here)
        print(f"calls to {number} are answered by agent '{agent}'")

    print("\nDone. Two things are left:\n"
          "1. In backend/.env, then restart the backend:\n"
          f"   CARELINE_TELEPHONY=livekit\n   CARELINE_PHONE_NUMBER={number}\n"
          "2. At your provider, send calls to the number (the trunk's 'origination') to your LiveKit SIP address:\n"
          "   LiveKit Cloud > Settings > Project > SIP URI, like sip:xxxx.sip.livekit.cloud")


async def status() -> None:
    async with _lk() as lk:
        for t in (await lk.sip.list_outbound_trunk(api.ListSIPOutboundTrunkRequest())).items:
            print(f"outbound  {t.sip_trunk_id}  {t.name}  {t.address}  {list(t.numbers)}")
        for t in (await lk.sip.list_inbound_trunk(api.ListSIPInboundTrunkRequest())).items:
            print(f"inbound   {t.sip_trunk_id}  {t.name}  {list(t.numbers)}")
        for r in (await lk.sip.list_dispatch_rule(api.ListSIPDispatchRuleRequest())).items:
            print(f"rule      {r.sip_dispatch_rule_id}  {r.name}  trunks={list(r.trunk_ids)}")


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(description="Connect a phone number to CareLine via LiveKit SIP")
    p.add_argument("command", choices=["setup", "status"])
    p.add_argument("--here", action="store_true", help="the voice agent on this computer answers, not the one on LiveKit's server")
    p.add_argument("--incoming", action="store_true", help="a number rented from LiveKit, which can only receive calls")
    a = p.parse_args()
    asyncio.run((incoming if a.incoming else setup)(a.here) if a.command == "setup" else status())


if __name__ == "__main__":
    main()
