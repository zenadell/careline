"""Runs the real CareLineAgent inside a LiveKit AgentSession, with a scripted
model standing in for Gemini. Proves the tool wiring (argument parsing into
SymptomReport, the red hook, the end of the call) works without any API key."""

import json
from pathlib import Path

from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, AgentSession, llm

from careline_voice.agent import CareLineAgent
from careline_voice.backend import LocalBackend
from careline_voice.controller import CallController
from careline_voice.prompts import checkin_instructions
from careline_voice.schema import CallType

DATA = Path(__file__).resolve().parents[1] / "data" / "demo_patients.json"


class _Stream(llm.LLMStream):
    def __init__(self, owner, step, **kw):
        super().__init__(owner, **kw)
        self._step = step

    async def _run(self) -> None:
        text, calls = self._step
        delta = llm.ChoiceDelta(
            role="assistant",
            content=text,
            tool_calls=[
                llm.FunctionToolCall(name=n, arguments=json.dumps(a), call_id=f"c{i}_{n}")
                for i, (n, a) in enumerate(calls)
            ],
        )
        self._event_ch.send_nowait(llm.ChatChunk(id="x", delta=delta))


class ScriptedLLM(llm.LLM):
    """Replies with the next scripted (text, [tool calls]) each time it is asked."""

    def __init__(self, steps):
        super().__init__()
        self.steps = list(steps)
        self.seen_tool_results: list[str] = []

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **_):
        for item in chat_ctx.items:
            if item.type == "function_call_output":
                self.seen_tool_results.append(item.output)
        step = self.steps.pop(0) if self.steps else ("", [])
        return _Stream(self, step, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options)


async def test_red_checkin_through_livekit_session(tmp_path):
    backend = LocalBackend(DATA, tmp_path)
    patient = backend.patients["p_amaka"]
    controller = CallController(backend, CallType.CHECKIN, patient, call_id="call_lk1")
    family_calls = []

    async def on_family_call(c):
        family_calls.append(c.help.family)

    agent = CareLineAgent(controller, checkin_instructions(patient), on_family_call=on_family_call)
    model = ScriptedLLM([
        ("Good afternoon o! Na CareLine. Na Amaka I dey talk to?", []),
        ("", [("record_symptoms", {"problems": [
            {"code": "severe_headache", "words": "head dey pain me", "strong": True, "still_there": True, "since": "yesterday"},
            {"code": "blurred_vision", "words": "eye dey blur", "still_there": True},
        ], "fine": ["swelling_face_hands"]})]),
        ("You suppose go Abakpa PHC now now. You fit go?", []),
        ("", [("get_help", {"can_go_now": False})]),
        ("I dey call Chinedu now now, make e carry you go.", [("finish_call", {  # his phone is still ringing
            "summary": "Too early."})]),
        ("", [("finish_call", {"reason": "caller_must_go", "summary": "Too early, too."})]),  # she is asked once to stay
        ("", [("finish_call", {"reason": "caller_must_go", "summary": "Amaka reports severe headache and blurred vision. RED."})]),
        ("Ok, bye.", []),
    ])

    async with AgentSession(llm=model) as session:
        await session.start(agent, capture_run=True)
        result = await session.run(user_input="Yes na me. My head dey pain me well well and my eye dey blur.")
        result.expect.contains_function_call(name="record_symptoms")
        assert not family_calls  # first she is asked if she can go
        result = await session.run(user_input="No o, I no fit.")
        result.expect.contains_function_call(name="get_help")

    assert controller.triage and controller.triage.level.value == "red"
    assert [s.code for s in controller.symptoms.values()] == ["severe_headache", "blurred_vision", "swelling_face_hands"]
    assert family_calls == ["Chinedu Okafor (husband)"]    # rung once
    assert controller.summary.startswith("Amaka reports")
    assert controller.finished
    assert any('"level": "red"' in r or "'level': 'red'" in r for r in model.seen_tool_results)
    assert backend.alerts[0]["patient_id"] == "p_amaka"
