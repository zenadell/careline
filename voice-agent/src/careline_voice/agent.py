"""The LiveKit agent: wires the call script and tools to a CallController."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from livekit.agents import Agent, RunContext, function_tool
from livekit.agents.beta.tools import EndCallTool

from .controller import CallController
from .schema import CallType, SymptomReport

OPENING = {
    CallType.CHECKIN: "The patient has just answered the phone. Greet her and start the check-in.",
    CallType.FAMILY_ALERT: "The emergency contact has just answered. Greet them and explain why you are calling.",
    CallType.EMERGENCY: "The caller has just been connected. Answer at once and ask what happened.",
}


@function_tool(name="end_call")
async def _text_end_call(context: RunContext) -> None:
    """Ends the current call. Call it only after save_call_summary and after saying goodbye."""
    agent = context.session.current_agent
    if isinstance(agent, CareLineAgent):
        agent.ended = True


class CareLineAgent(Agent):
    def __init__(
        self,
        controller: CallController,
        instructions: str,
        on_red: Callable[[CallController], Awaitable[None]] | None = None,
        phone_call: bool = True,
        greet_on_enter: bool = True,
    ) -> None:
        # On a real call end_call hangs up. In text chat mode there is no room to hang up,
        # so a plain tool stands in.
        tools = [EndCallTool(
            extra_description="Only after save_call_summary has been called and you have said goodbye.",
            end_instructions=None,
            ignore_on_enter=True,
        )] if phone_call else [_text_end_call]
        super().__init__(instructions=instructions, tools=tools)
        self.ended = False
        # Outbound calls greet only once the phone is answered (see worker.py).
        self._greet_on_enter = greet_on_enter
        self.controller = controller
        self._on_red = on_red
        self._red_handled = False

    async def on_enter(self) -> None:
        if self._greet_on_enter:
            self.greet()

    def greet(self) -> None:
        self.session.generate_reply(instructions=OPENING[self.controller.call_type])

    @function_tool
    async def record_symptoms(self, context: RunContext, symptoms: list[SymptomReport]) -> dict:
        """Send the symptoms you heard to the CareLine rule engine, which decides urgency.

        Args:
            symptoms: Every symptom you asked about or heard, with present true or false.
        """
        result = await self.controller.record_symptoms(symptoms)
        if result["level"] == "red" and self._on_red and not self._red_handled:
            self._red_handled = True
            await self._on_red(self.controller)
        return result

    @function_tool
    async def record_location(self, context: RunContext, description: str) -> dict:
        """Record where the caller is right now, in their own words.

        Args:
            description: The place as the caller described it: landmark, junction, church, market, street, town.
        """
        return await self.controller.record_location(description)

    @function_tool
    async def save_call_summary(self, context: RunContext, summary: str) -> str:
        """Save a short summary of this call for the nurse.

        Args:
            summary: 2 to 3 sentences in English: who you spoke to, what they reported, what they were told.
        """
        return self.controller.save_call_summary(summary)
