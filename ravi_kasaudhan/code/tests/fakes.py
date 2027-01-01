"""An offline world for the tests: a scripted model, a fixed search result and fixed pages."""

from lead_agent.clients.llm import Reply, ToolCall
from lead_agent.config import Settings
from lead_agent.context import Clients, RunContext
from lead_agent.schemas import CrmAccount, Page, SearchResult
from lead_agent.tracing import RunLog

ACME_URL = "https://news.example/acme"
ACME_TEXT = (
    "Acme Ltd was fined by the regulator for weak anti-money laundering controls. " * 5 + "1 March 2026."
)
ACME_QUOTE = ACME_TEXT[:76]


def call(name: str, **args) -> ToolCall:
    return ToolCall(name, args)


def event(**changes) -> dict:
    fields = {
        "url": ACME_URL,
        "quote": ACME_QUOTE,
        "event_date": "2026-03-01",
        "event_kind": "enforcement",
        "summary": "Acme was fined.",
    }
    return fields | changes


def account(name: str, domain: str, status: str = "Customer", notes: str = "") -> CrmAccount:
    return CrmAccount(
        account_name=name,
        domain=domain,
        status=status,
        employees=100,
        last_activity_date="2026-09-01",
        notes=notes,
        quote=f"{name},{domain},{status},100,2026-09-01",
    )


class FakeChat:
    """Replies with the next scripted tool calls; once the script runs out it just talks."""

    def __init__(self, script: list[list[ToolCall]]):
        self.script = list(script)
        self.sent: list[tuple[str, list[str]]] = []  # each turn: the text, and the tool outputs

    async def send(self, text="", results=()) -> Reply:
        self.sent.append((text, [result.output for result in results]))
        calls = self.script.pop(0) if self.script else []
        return Reply(
            text="" if calls else "thinking...",
            tool_calls=calls,
            input_tokens=100,
            output_tokens=10,
            replayed_seconds=2.0,
        )


class FakeLLM:
    """Gives each new chat the next script."""

    def __init__(self, *scripts: list[list[ToolCall]]):
        self.scripts = list(scripts)
        self.chats: list[FakeChat] = []

    def new_chat(self, system, tools, thinking) -> FakeChat:
        self.chats.append(FakeChat(self.scripts.pop(0) if self.scripts else []))
        return self.chats[-1]


class FakeSearch:
    def __init__(self):
        self.queries: list[str] = []

    async def search(self, query, recent):
        self.queries.append(query)
        return [SearchResult(title="Acme fined", url=ACME_URL, snippet="Globex bought Acme.")]


class FakeFetcher:
    def __init__(self, pages: dict[str, str] | None = None):
        self.pages = pages or {ACME_URL: ACME_TEXT}

    async def fetch(self, url):
        if url in self.pages:
            return Page(url=url, text=self.pages[url])
        return Page(url=url, error="HTTP 404")


def run_context(tmp_path, *scripts, accounts=(), pages=None, search=None, **settings) -> RunContext:
    clients = Clients(FakeLLM(*scripts), search or FakeSearch(), FakeFetcher(pages))
    log = RunLog(tmp_path / "log.jsonl")
    return RunContext(Settings(**settings), clients, list(accounts), log)
