"""The research agent for one company: the LLM picks the next tool, code runs it, until the step is done.

Two steps share one conversation, so what the agent learned about identity (a former name, a parent)
carries into the signal search. Code decides between the steps whether step 2 runs at all.
"""

from lead_agent.agent.tools import TOOLS, Toolbox
from lead_agent.clients.llm import LLMClient, ToolResult
from lead_agent.config import Settings
from lead_agent.prompts import load_prompt
from lead_agent.schemas import Entity, Evidence


class Researcher:
    def __init__(self, llm: LLMClient, toolbox: Toolbox, settings: Settings):
        self.toolbox = toolbox
        self.settings = settings
        self.trace = toolbox.trace
        self.log = toolbox.log
        system = load_prompt(
            "system",
            run_date=settings.run_date,
            max_searches=settings.max_searches,
            max_pages=settings.max_pages,
        )
        self.chat = llm.new_chat(system, TOOLS)
        self.pending: list[ToolResult] = []  # results of the last tool calls, sent with the next message

    async def identify(self, name: str, country: str, domain_hint: str | None) -> Entity | None:
        """Step 1. Code first searches for renames, parents and subsidiaries, and flags any customer
        of ours that the results name, so a link to a customer is always looked for."""
        prompt = load_prompt(
            "identity",
            name=name,
            country=country,
            domain_hint=domain_hint or "none",
            identity_results=await self.toolbox.identity_searches(name),
        )
        await self._run_step("identity", prompt, done_tool="record_entity")
        return self.toolbox.entity

    async def find_signals(self, name: str, country: str, entity: Entity) -> list[Evidence]:
        """Step 2: regulatory, hiring and M&A events. Code runs the baseline searches first,
        so every area is covered however the agent behaves; the agent then digs deeper.

        What step 1 read is dropped from the conversation: the step 2 prompt carries what it found
        (written by code from record_entity), so step 1's pages are not re-sent with every call."""
        self.chat.forget_inputs()
        prompt = load_prompt(
            "signals",
            name=name,
            country=country,
            domain=entity.official_domain or "unknown",
            former_names=", ".join(entity.former_names) or "none",
            parent=entity.parent or "none",
            subsidiaries=", ".join(entity.subsidiaries) or "none",
            window_start=self.settings.window_start,
            run_date=self.settings.run_date,
            baseline_results=await self.toolbox.baseline_searches(name, country),
        )
        await self._run_step("signals", prompt, done_tool="finish")
        return self.toolbox.evidence

    async def _run_step(self, step: str, prompt: str, done_tool: str) -> None:
        self.toolbox.step = step
        self.toolbox.done = False
        message: str | None = prompt
        for _ in range(self.settings.max_turns_per_phase):
            if self.trace.tokens >= self.settings.max_tokens:
                self.log.write(self.trace.company_id, "stopped", step=step, reason="token budget")
                return
            reply = await self.chat.send(message, self.pending)
            self.trace.input_tokens += reply.input_tokens
            self.trace.output_tokens += reply.output_tokens
            self.trace.replayed_seconds += reply.replayed_seconds
            if reply.text:
                self.log.write(self.trace.company_id, "agent_says", step=step, text=reply.text[:500])

            self.pending = [ToolResult(call, await self.toolbox.run(call)) for call in reply.tool_calls]
            if self.toolbox.done:
                return
            # The agent stopped calling tools without finishing: remind it once per turn.
            message = None if reply.tool_calls else load_prompt("continue", done_tool=done_tool)
        self.log.write(self.trace.company_id, "stopped", step=step, reason="turn limit")
