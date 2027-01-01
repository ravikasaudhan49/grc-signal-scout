"""The LLM, seen as a chat that can call tools. Gemini today, behind a small interface.

A chat only ever grows at the end. Gemini bills the unchanged start of a conversation at a tenth of
the price, so text is trimmed before it goes in and never edited afterwards.

Each reply is also saved on disk, keyed by everything the model was shown. A second run with the same
prompts replays the first one exactly; any change in what the model sees makes a new call.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel

from lead_agent.cache import Cache

# The SDK retries rate limits, server errors and timeouts. It waits 2, 4, ... 64s between attempts:
# long enough to outlast a per-minute rate limit.
RETRY = types.HttpRetryOptions(attempts=7, initial_delay=2, max_delay=64)
# A connection that drops in the middle of a reply is left to us.
DROPPED = (httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError)
DROPPED_ATTEMPTS = 3
TIMEOUT_MS = 90_000


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]
    id: str | None = None


@dataclass(frozen=True)
class ToolResult:
    call: ToolCall
    output: str


@dataclass(frozen=True)
class Reply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    replayed_seconds: float = 0.0  # on a replay, how long the original call took


class Chat(Protocol):
    async def send(self, text: str = "", results: Sequence[ToolResult] = ()) -> Reply: ...


class LLMClient(Protocol):
    def new_chat(self, system: str, tools: list[Tool], thinking: str) -> Chat: ...


class GeminiClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str, model: str, cache: Cache):
        options = types.HttpOptions(httpx_async_client=http, timeout=TIMEOUT_MS, retry_options=RETRY)
        self.api = genai.Client(api_key=api_key, http_options=options)
        self.model = model
        self.cache = cache

    def new_chat(self, system: str, tools: list[Tool], thinking: str) -> "GeminiChat":
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[declaration(tool) for tool in tools])],
            thinking_config=types.ThinkingConfig(thinking_level=thinking),
            # We run the tools ourselves, so every step is checked and logged.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        return GeminiChat(self, config)


class GeminiChat:
    def __init__(self, llm: GeminiClient, config: types.GenerateContentConfig):
        self.llm = llm
        self.config = config
        self.history: list[types.Content] = []

    async def send(self, text: str = "", results: Sequence[ToolResult] = ()) -> Reply:
        parts = [answer(result) for result in results]
        if text:
            parts.append(types.Part.from_text(text=text))
        self.history.append(types.Content(role="user", parts=parts))

        key = {
            "model": self.llm.model,
            "config": as_json(self.config),
            "history": [as_json(content) for content in self.history],
        }
        saved = self.llm.cache.get("llm", key)
        replayed_seconds = saved["seconds"] if saved else 0.0
        if saved is None:
            saved = await self._generate()
            self.llm.cache.put("llm", key, saved)

        content = types.Content.model_validate(saved["content"])
        self.history.append(content)
        parts = content.parts or []
        return Reply(
            text="".join(part.text for part in parts if part.text and not part.thought),
            tool_calls=[
                ToolCall(call.name, dict(call.args or {}), call.id)
                for part in parts
                if (call := part.function_call)
            ],
            input_tokens=saved["input_tokens"],
            cached_tokens=saved["cached_tokens"],
            output_tokens=saved["output_tokens"],
            replayed_seconds=replayed_seconds,
        )

    async def _generate(self) -> dict[str, Any]:
        """One live call, as the JSON we keep on disk."""
        started = time.monotonic()
        response = await self._call()
        candidate = response.candidates[0] if response.candidates else None
        content = candidate.content if candidate else None
        usage = response.usage_metadata
        return {
            "content": as_json(content or types.Content(role="model", parts=[])),
            "input_tokens": usage.prompt_token_count or 0,
            "cached_tokens": usage.cached_content_token_count or 0,
            # Thinking tokens are billed as output, so they count.
            "output_tokens": (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
            "seconds": round(time.monotonic() - started, 1),
        }

    async def _call(self) -> types.GenerateContentResponse:
        for attempt in range(1, DROPPED_ATTEMPTS + 1):
            try:
                return await self.llm.api.aio.models.generate_content(
                    model=self.llm.model, contents=self.history, config=self.config
                )
            except DROPPED:
                if attempt == DROPPED_ATTEMPTS:
                    raise


def as_json(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude_none=True)


def answer(result: ToolResult) -> types.Part:
    """The id ties the output to its call, so two searches in one turn are never mixed up."""
    call = result.call
    response = types.FunctionResponse(id=call.id, name=call.name, response={"output": result.output})
    return types.Part(function_response=response)


def declaration(tool: Tool) -> types.FunctionDeclaration:
    return types.FunctionDeclaration(
        name=tool.name,
        description=tool.description,
        parameters_json_schema=slim(tool.args.model_json_schema()),
    )


def slim(schema: Any) -> Any:
    """The JSON schema without what the model does not need: titles, defaults, and our docstrings.
    The tools are sent with every call, so every word here is paid for many times."""
    if isinstance(schema, list):
        return [slim(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    dropped = {"title", "default"}
    if "properties" in schema or "enum" in schema:  # a class: its description is the Python docstring
        dropped.add("description")
    slimmed = {key: slim(value) for key, value in schema.items() if key not in dropped}
    if "properties" in schema:  # field names are kept whatever they are called
        slimmed["properties"] = {name: slim(value) for name, value in schema["properties"].items()}
    return slimmed
