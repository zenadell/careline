"""Connect a phone number to CareLine in one command.

Creates (or reuses, by name) in your LiveKit project:
  * an outbound SIP trunk: how CareLine rings mothers and their families,
  * an inbound SIP trunk for the CareLine number, and
  * a dispatch rule that sends every call to that number to agent `careline` (the emergency line).

Works with any SIP provider LiveKit supports (Twilio, Plivo, Telnyx, ...). Reads from .env:
  LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
  CARELINE_PHONE_NUMBER    the number you bought, E.164 (+1415...)
  SIP_TERMINATION_URI      provider's SIP address for outgoing calls (Twilio: <name>.pstn.twilio.com)
  SIP_USERNAME, SIP_PASSWORD   the credential list you attached to that trunk at the provider

Usage:  uv run careline-phone setup     (prints the SIP_OUTBOUND_TRUNK_ID to put in .env)
        uv run careline-phone status
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from dotenv import load_dotenv
from livekit import api

from .config import AGENT_NAME

OUT_NAME = "careline-outbound"
IN_NAME = "careline-inbound"
RULE_NAME = "careline-emergency-line"


def _need(*names: str) -> dict[str, str]:
    missing = [n for n in names if not os.getenv(n)]
    if missing:
        sys.exit("Missing in .env: " + ", ".join(missing))
    return {n: os.environ[n] for n in names}


def _lk() -> api.LiveKitAPI:
    v = _need("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
    return api.LiveKitAPI(v["LIVEKIT_URL"], v["LIVEKIT_API_KEY"], v["LIVEKIT_API_SECRET"])


async def setup() -> None:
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
            print("outbound trunk already exists")

        ins = (await lk.sip.list_inbound_trunk(api.ListSIPInboundTrunkRequest())).items
        inbound = next((t for t in ins if t.name == IN_NAME), None)
        if inbound is None:
            inbound = await lk.sip.create_inbound_trunk(api.CreateSIPInboundTrunkRequest(trunk=api.SIPInboundTrunkInfo(
                name=IN_NAME, numbers=[number], krisp_enabled=True)))
            print("created inbound trunk")
        else:
            print("inbound trunk already exists")

        rules = (await lk.sip.list_dispatch_rule(api.ListSIPDispatchRuleRequest())).items
        if not any(r.name == RULE_NAME for r in rules):
            await lk.sip.create_dispatch_rule(api.CreateSIPDispatchRuleRequest(
                name=RULE_NAME, trunk_ids=[inbound.sip_trunk_id],
                rule=api.SIPDispatchRule(dispatch_rule_individual=api.SIPDispatchRuleIndividual(
                    room_prefix="careline-emergency-")),
                room_config=api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=AGENT_NAME)])))
            print("created dispatch rule (calls to the number go to agent 'careline')")
        else:
            print("dispatch rule already exists")

    print("\nDone. Put this in voice-agent/.env:\n")
    print(f"SIP_OUTBOUND_TRUNK_ID={out.sip_trunk_id}\n")
    print("For calls INTO the number (emergency line), point your provider's trunk 'origination' at your\n"
          "LiveKit SIP URI (LiveKit Cloud > Settings > Project > SIP URI, like sip:xxxx.sip.livekit.cloud).")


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
    a = p.parse_args()
    asyncio.run(setup() if a.command == "setup" else status())


if __name__ == "__main__":
    main()
