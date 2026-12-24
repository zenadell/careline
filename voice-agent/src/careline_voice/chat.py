"""Text chat with the real CareLine agent (same prompts and tools as the phone
calls) using a Gemini text model. Use it to test the Pidgin scripts and symptom
extraction fast, before any phone is involved. Needs GOOGLE_API_KEY.

    uv run careline-chat checkin --patient p_amaka
    uv run careline-chat emergency --phone +2348000000005
    uv run careline-chat family_alert --patient p_amaka
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os

from livekit.agents import AgentSession
from livekit.plugins import google

from .agent import CareLineAgent
from .config import Settings, make_backend
from .controller import CallController
from .prompts import checkin_instructions, emergency_instructions, family_alert_instructions
from .schema import CallType


def _print_events(result) -> None:
    for ev in result.events:
        if ev.type == "message" and ev.item.role == "assistant" and ev.item.text_content:
            print(f"\nCareLine: {ev.item.text_content}")
        elif ev.type == "function_call":
            print(f"   [tool call] {ev.item.name}({ev.item.arguments})")
        elif ev.type == "function_call_output":
            print(f"   [tool result] {ev.item.output}")


async def build(call_type: CallType, patient_id: str | None, phone: str | None, call_id: str | None = None):
    s = Settings()
    backend = make_backend(s)
    if call_id:  # a call the backend created (CARELINE_BACKEND=http)
        call = await backend.get_call_context(call_id, {})
    elif call_type == CallType.EMERGENCY:
        call = await backend.start_inbound(phone)
    else:  # local mode
        call = await backend.get_call_context(f"chat_{call_type.value}",
                                              {"call_type": call_type.value, "patient_id": patient_id})
    patient = call.patient
    if call.call_type == CallType.EMERGENCY:
        controller = CallController(backend, call.call_type, patient, caller_phone=phone, call_id=call.call_id)
        instructions = emergency_instructions(patient)
    elif call.call_type == CallType.FAMILY_ALERT:
        contact = patient.emergency_contact
        controller = CallController(backend, call.call_type, patient, caller_phone=contact.phone,
                                    language=contact.language, call_id=call.call_id)
        instructions = family_alert_instructions(contact, patient, call.reason or "danger signs")
    else:
        controller = CallController(backend, call.call_type, patient, caller_phone=patient.phone, call_id=call.call_id,
                                    told_earlier=call.told_earlier)
        instructions = checkin_instructions(patient, told=call.told_earlier if call.reason else None)
    return s, controller, CareLineAgent(controller, instructions)


async def chat(call_type: CallType, patient_id: str | None, phone: str | None, call_id: str | None = None) -> None:
    if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GOOGLE_GENAI_USE_VERTEXAI")):
        raise SystemExit("Set GOOGLE_API_KEY in voice-agent/.env first (free key: https://aistudio.google.com/apikey)")
    s, controller, agent = await build(call_type, patient_id, phone, call_id)
    print(f"--- CareLine {call_type.value} chat (type your replies as the {'caller' if call_type == CallType.EMERGENCY else 'person'}; "
          "'quit' to stop) ---")
    async with google.LLM(model=s.gemini_text_model) as llm, AgentSession(llm=llm) as session:
        _print_events(await session.start(agent, capture_run=True))
        while not controller.finished:
            try:
                line = input("\nYou: ").strip()
            except EOFError:
                break
            if line.lower() in {"quit", "exit"}:
                break
            if line:
                _print_events(await session.run(user_input=line))
    report = await controller.finish(outcome="completed")
    print("\n--- call report ---")
    print(json.dumps(report.model_dump(mode="json", exclude={"transcript"}), indent=2))


def main() -> None:
    p = argparse.ArgumentParser(description="Text chat with the CareLine agent")
    p.add_argument("call_type", choices=[c.value for c in CallType])
    p.add_argument("--patient", default="p_amaka")
    p.add_argument("--phone", default=None, help="caller number for the emergency line")
    p.add_argument("--call-id", default=None, help="a ringing call created by the backend (CARELINE_BACKEND=http)")
    a = p.parse_args()
    asyncio.run(chat(CallType(a.call_type), a.patient, a.phone, a.call_id))


if __name__ == "__main__":
    main()
