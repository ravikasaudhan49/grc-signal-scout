import httpx
from pydantic import BaseModel

from lead_agent.agent.tools import IdentityTools, SignalTools
from lead_agent.cache import Cache
from lead_agent.clients.llm import GeminiClient, Tool, ToolCall, ToolResult, slim


class Args(BaseModel):
    """A note for programmers."""

    title: str | None = None


def chat(tmp_path, *tools, http=None):
    llm = GeminiClient(http or httpx.AsyncClient(), "test-key", "gemini-3.8-flash", Cache(tmp_path))
    return llm.new_chat("system", list(tools), "low")


def test_tool_schemas_are_slim_but_complete():
    assert slim(Args.model_json_schema()) == {
        "type": "object",
        "properties": {"title": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
    }
    for tool in IdentityTools.tools + SignalTools.tools:
        assert slim(tool.args.model_json_schema())["properties"].keys() == tool.args.model_fields.keys()


async def test_a_saved_reply_is_replayed_with_its_cost_and_time(tmp_path, monkeypatch):
    live_calls = []

    async def generate(self):
        live_calls.append(1)
        call = {"name": "read_page", "args": {"url": "u"}, "id": "a1"}
        numbers = {"input_tokens": 9, "cached_tokens": 5, "output_tokens": 2, "seconds": 3.5}
        return {"content": {"role": "model", "parts": [{"function_call": call}]}, **numbers}

    monkeypatch.setattr("lead_agent.clients.llm.GeminiChat._generate", generate)
    first = await chat(tmp_path).send("hello")
    replay = await chat(tmp_path).send("hello")

    assert first.tool_calls == replay.tool_calls == [ToolCall("read_page", {"url": "u"}, "a1")]
    assert (first.replayed_seconds, replay.replayed_seconds, replay.cached_tokens) == (0.0, 3.5, 5)
    assert len(live_calls) == 1
    await chat(tmp_path, Tool("read_page", "Read.", Args)).send("hello")  # other tools: a new call
    assert len(live_calls) == 2


async def test_tool_outputs_go_back_with_the_id_of_their_call(tmp_path, monkeypatch):
    async def generate(self):
        numbers = {"input_tokens": 1, "cached_tokens": 0, "output_tokens": 1, "seconds": 0}
        return {"content": {"role": "model"}, **numbers}

    monkeypatch.setattr("lead_agent.clients.llm.GeminiChat._generate", generate)
    conversation = chat(tmp_path)
    await conversation.send("", [ToolResult(ToolCall("read_page", {}, "a1"), "page text")])
    response = conversation.history[0].parts[0].function_response
    assert response.id == "a1" and response.response == {"output": "page text"}


async def test_a_dropped_connection_is_retried(tmp_path):
    requests = []

    def answer(request):
        requests.append(request)
        if len(requests) == 1:
            raise httpx.ReadError("connection dropped")
        content = {"role": "model", "parts": [{"text": "hi"}]}
        return httpx.Response(200, json={"candidates": [{"content": content}], "usageMetadata": {}})

    http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    assert (await chat(tmp_path, http=http).send("hello")).text == "hi"
    assert len(requests) == 2
