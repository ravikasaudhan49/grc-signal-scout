"""The LLM, seen as a chat that can call tools. Gemini today, behind a small interface.

Each reply is cached by the full conversation so far. A second run with the same prompts
replays the first one exactly; a changed prompt changes the key and calls the model again.
"""

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from lead_agent.cache import Cache

RETRY_CODES = {429, 500, 503}
MAX_ATTEMPTS = 7  # waits 2, 4, ... 64s: long enough to outlast a per-minute rate limit
MAX_WAIT_SECONDS = 64
FORGOTTEN = "(removed: no longer needed)"


@dataclass
class Tool:
    name: str
    description: str
    args: type[BaseModel]


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass
class ToolResult:
    call: ToolCall
    output: str


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    replayed_seconds: float = 0.0  # on a cache hit, how long the original call took


class Chat(Protocol):
    async def send(self, text: str | None = None, results: list[ToolResult] | None = None) -> Reply: ...

    def forget_inputs(self) -> None: ...


class LLMClient(Protocol):
    def new_chat(self, system: str, tools: list[Tool]) -> Chat: ...


class GeminiClient:
    def __init__(self, api_key: str, model: str, temperature: float | None, cache: Cache):
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.temperature = temperature
        self.cache = cache

    def new_chat(self, system: str, tools: list[Tool]) -> "GeminiChat":
        return GeminiChat(self, system, tools)


class GeminiChat:
    def __init__(self, llm: GeminiClient, system: str, tools: list[Tool]):
        self.llm = llm
        self.history: list[types.Content] = []
        self.tool_names = [tool.name for tool in tools]
        self.config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=llm.temperature,
            tools=[types.Tool(function_declarations=[declaration(tool) for tool in tools])],
            # We run the tools ourselves, so every step is checked and logged.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

    async def send(self, text: str | None = None, results: list[ToolResult] | None = None) -> Reply:
        parts = [
            types.Part.from_function_response(name=result.call.name, response={"output": result.output})
            for result in results or []
        ]
        if text:
            parts.append(types.Part.from_text(text=text))
        self.history.append(types.Content(role="user", parts=parts))

        key = {
            "model": self.llm.model,
            "temperature": self.llm.temperature,
            "system": self.config.system_instruction,
            "tools": self.tool_names,
            "history": [content.model_dump(mode="json", exclude_none=True) for content in self.history],
        }
        cached = self.llm.cache.get("llm", key)
        replayed_seconds = cached.get("seconds", 0.0) if cached else 0.0
        if cached is None:
            started = time.monotonic()
            cached = await self._generate()
            cached["seconds"] = round(time.monotonic() - started, 1)
            self.llm.cache.put("llm", key, cached)

        content = types.Content.model_validate(cached["content"])
        self.history.append(content)
        return to_reply(content, cached["input_tokens"], cached["output_tokens"], replayed_seconds)

    def forget_inputs(self) -> None:
        """Replaces everything we sent so far (prompts, search results, pages) with a short marker.
        The model's own calls stay, so the conversation keeps its shape; later calls stop re-sending
        text that is no longer needed."""
        for content in self.history:
            if content.role != "user":
                continue
            for part in content.parts or []:
                if part.function_response:
                    part.function_response.response = {"output": FORGOTTEN}
                elif part.text:
                    part.text = FORGOTTEN

    async def _generate(self) -> dict[str, Any]:
        response = await self._call_with_retry()
        candidate = response.candidates[0] if response.candidates else None
        content = (
            candidate.content if candidate and candidate.content else types.Content(role="model", parts=[])
        )
        usage = response.usage_metadata
        return {
            "content": content.model_dump(mode="json", exclude_none=True),
            "input_tokens": usage.prompt_token_count or 0,
            # Thinking tokens are billed as output, so they count.
            "output_tokens": (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
        }

    async def _call_with_retry(self) -> types.GenerateContentResponse:
        attempt = 1
        while True:
            try:
                return await self.llm.client.aio.models.generate_content(
                    model=self.llm.model, contents=self.history, config=self.config
                )
            except errors.APIError as error:
                # A daily quota asks for hours, not seconds: waiting won't help, so fail now.
                retryable = error.code in RETRY_CODES and requested_wait(error) <= MAX_WAIT_SECONDS
                if not retryable or attempt == MAX_ATTEMPTS:
                    raise
                await asyncio.sleep(min(2**attempt, MAX_WAIT_SECONDS))
                attempt += 1


def requested_wait(error: errors.APIError) -> float:
    """Seconds the API asks us to wait before retrying ('79923s' in a RetryInfo detail), or 0."""
    details = (error.details or {}).get("error", {}).get("details", [])
    for detail in details:
        delay = str(detail.get("retryDelay", ""))
        if delay.endswith("s"):
            return float(delay[:-1])
    return 0.0


def declaration(tool: Tool) -> types.FunctionDeclaration:
    return types.FunctionDeclaration(
        name=tool.name,
        description=tool.description,
        parameters_json_schema=tool.args.model_json_schema(),
    )


def to_reply(content: types.Content, input_tokens: int, output_tokens: int, replayed_seconds: float) -> Reply:
    parts = content.parts or []
    return Reply(
        text="".join(part.text for part in parts if part.text and not part.thought),
        tool_calls=[
            ToolCall(name=part.function_call.name, args=dict(part.function_call.args or {}))
            for part in parts
            if part.function_call
        ],
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        replayed_seconds=replayed_seconds,
    )
