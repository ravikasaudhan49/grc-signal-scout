"""The agent loop, offline: a scripted fake LLM, fake search and fake pages."""

from lead_agent.agent.loop import Researcher
from lead_agent.agent.tools import Toolbox
from lead_agent.clients.llm import Reply, ToolCall
from lead_agent.config import Settings
from lead_agent.schemas import CrmAccount, Entity, Page, Purpose, SearchResult
from lead_agent.tracing import RunLog, Trace

PAGE_TEXT = "Acme Ltd was fined by the regulator for weak anti-money laundering controls. " * 5
GLOBEX = CrmAccount(
    account_name="Globex Inc",
    domain="globex.com",
    status="Customer",
    employees=100,
    last_activity_date="2026-09-01",
    notes="",
    quote="Globex Inc,globex.com,Customer,100,2026-09-01",
)


class ScriptedChat:
    """Replies with the next scripted tool calls; once the script runs out it just talks."""

    def __init__(self, script: list[list[ToolCall]]):
        self.script = script
        self.sent: list[tuple[str | None, list]] = []
        self.forgot = 0

    def forget_inputs(self):
        self.forgot += 1

    async def send(self, text=None, results=None) -> Reply:
        self.sent.append((text, results or []))
        calls = self.script.pop(0) if self.script else []
        return Reply(
            text="" if calls else "thinking...",
            tool_calls=calls,
            input_tokens=100,
            output_tokens=10,
            replayed_seconds=2.0,  # as if every reply came from the cache
        )


class FakeLLM:
    def __init__(self, script):
        self.chat = ScriptedChat(script)

    def new_chat(self, system, tools):
        return self.chat


class FakeSearch:
    async def search(self, query, recent):
        return [
            SearchResult(title="Acme fined", url="https://news.example/acme", snippet="Globex bought Acme.")
        ]


class FakeFetcher:
    async def fetch(self, url):
        return Page(url=url, text=PAGE_TEXT)


def researcher(script, tmp_path, customers=(), **overrides) -> Researcher:
    settings = Settings(**overrides)
    log = RunLog(tmp_path / "log.jsonl")
    toolbox = Toolbox(FakeSearch(), FakeFetcher(), settings, Trace("C1"), log, list(customers))
    return Researcher(FakeLLM(script), toolbox, settings)


def call(name: str, **args) -> ToolCall:
    return ToolCall(name=name, args=args)


async def test_identity_then_signals(tmp_path):
    agent = researcher(
        [
            [call("web_search", query="Acme official site", purpose="identity")],
            [call("record_entity", official_domain="acme.com", former_names=["Old Acme"])],
            [  # several independent calls in one turn
                call("read_page", url="https://news.example/acme"),
                call("web_search", query="Old Acme regulator", purpose="regulatory"),
            ],
            [
                call(
                    "record_evidence",
                    events=[
                        {
                            "url": "https://news.example/acme",
                            "quote": PAGE_TEXT[:60],
                            "event_date": "2026-03-01",
                            "event_kind": "enforcement",
                            "summary": "Fined.",
                        },
                        {
                            "url": "https://news.example/acme",
                            "quote": PAGE_TEXT[:70],
                            "event_date": None,
                            "event_kind": "investigation",
                            "summary": "Inquiry.",
                        },
                    ],
                )
            ],
            [call("finish")],
        ],
        tmp_path,
    )
    entity = await agent.identify("Acme", "UK", None)
    evidence = await agent.find_signals("Acme", "UK", entity)

    assert entity.official_domain == "acme.com"
    assert agent.chat.forgot == 1  # step 1's inputs are dropped before step 2...
    assert "official website acme.com; former names: Old Acme" in agent.chat.sent[2][0]  # ...summarised
    assert [e.event_kind for e in evidence] == ["enforcement", "investigation"]
    assert evidence[1].event_date is None
    assert agent.toolbox.searched == set(Purpose)
    assert agent.trace.searches == 2 + 1 + 3 + 1  # code and agent identity, baseline, one follow-up
    assert agent.trace.urls_read == ["https://news.example/acme"]
    assert agent.trace.tokens == 5 * 110  # the baseline searches cost no LLM turns
    assert agent.trace.replayed_seconds == 5 * 2.0  # replays still report the original LLM time


async def test_baseline_searches_cover_every_signal_area(tmp_path):
    agent = researcher([[call("finish")]], tmp_path)
    await agent.find_signals("Acme", "UK", Entity())

    assert agent.toolbox.searched == {Purpose.REGULATORY, Purpose.HIRING, Purpose.MA}
    assert "Acme fined" in agent.chat.sent[0][0]  # baseline results are in the step 2 prompt


async def test_search_budget_is_enforced(tmp_path):
    agent = researcher(
        [[call("web_search", query="more", purpose="ma")], [call("finish")]], tmp_path, max_searches=3
    )
    await agent.find_signals("Acme", "UK", Entity())

    assert agent.trace.searches == 3
    assert "budget used up" in agent.chat.sent[-1][1][0].output


async def test_turn_limit_stops_an_agent_that_never_finishes(tmp_path):
    agent = researcher([], tmp_path, max_turns_per_phase=3)
    entity = await agent.identify("Acme", "UK", None)

    assert entity is None
    assert len(agent.chat.sent) == 3


async def test_bad_arguments_become_an_error_not_a_crash(tmp_path):
    agent = researcher([[call("read_page")], [call("finish")]], tmp_path)
    await agent.find_signals("Acme", "UK", Entity())

    assert agent.trace.errors == 1
    assert agent.chat.sent[-1][1][0].output.startswith("error: invalid arguments")


async def test_evidence_from_an_unread_page_is_refused_with_a_reason(tmp_path):
    event = {
        "url": "https://unread.example",
        "quote": PAGE_TEXT[:60],
        "event_date": "2026-03-01",
        "event_kind": "enforcement",
        "summary": "Fined.",
    }
    agent = researcher([[call("record_evidence", events=[event])], [call("finish")]], tmp_path)
    await agent.find_signals("Acme", "UK", Entity())

    assert agent.toolbox.evidence == []
    assert agent.toolbox.unconfirmed == {"https://unread.example"}
    assert "page was not read" in agent.chat.sent[-1][1][0].output


async def test_unverifiable_old_evidence_does_not_block_cold(tmp_path):
    event = {
        "url": "https://unread.example",
        "quote": PAGE_TEXT[:60],
        "event_date": "2019-03-01",
        "event_kind": "enforcement",
        "summary": "Fined long ago.",
    }
    agent = researcher([[call("record_evidence", events=[event])], [call("finish")]], tmp_path)
    await agent.find_signals("Acme", "UK", Entity())

    assert agent.toolbox.unconfirmed == set()


async def test_unverifiable_customer_link_keeps_the_identity_step_open(tmp_path):
    bad_link = call(
        "record_entity",
        official_domain="acme.com",
        customer_link={"customer": "Globex Inc", "url": "https://unread.example", "quote": PAGE_TEXT[:60]},
    )
    agent = researcher([[bad_link]], tmp_path, max_turns_per_phase=2)
    entity = await agent.identify("Acme", "UK", None)

    assert entity.official_domain == "acme.com"
    assert not agent.toolbox.done
    assert "link evidence failed" in agent.chat.sent[1][1][0].output


async def test_customers_named_in_step_1_results_are_flagged_once(tmp_path):
    agent = researcher(
        [
            [call("web_search", query="Acme owner", purpose="identity")],
            [call("record_entity", official_domain="acme.com")],
            [call("web_search", query="Acme fine", purpose="regulatory")],
            [call("finish")],
        ],
        tmp_path,
        customers=[GLOBEX],
    )
    await agent.identify("Acme", "UK", None)
    await agent.find_signals("Acme", "UK", Entity())

    step_1_prompt, step_2_prompt = agent.chat.sent[0][0], agent.chat.sent[2][0]
    assert step_1_prompt.count("names our customer Globex Inc (globex.com)") == 1
    assert "note_from_code" not in agent.chat.sent[1][1][0].output  # already flagged
    assert "note_from_code" not in step_2_prompt  # only step 1 looks for customer links


async def test_identity_research_cannot_use_up_the_signal_searches(tmp_path):
    more = [call("web_search", query=f"Acme identity {n}", purpose="identity") for n in range(6)]
    agent = researcher([more, [call("record_entity", official_domain="acme.com")]], tmp_path)
    await agent.identify("Acme", "UK", None)

    assert agent.trace.searches == 6  # 2 by code + 4 by the agent; the rest were refused
    assert "Identity search budget used up" in agent.chat.sent[1][1][-1].output


async def test_identity_corrected_during_signals_keeps_the_step_open(tmp_path):
    link = {"customer": "Globex Inc", "url": "https://news.example/acme", "quote": PAGE_TEXT[:60]}
    event = {
        "url": "https://news.example/acme",
        "quote": PAGE_TEXT[:60],
        "event_date": "2026-03-01",
        "event_kind": "enforcement",
        "summary": "Fined.",
    }
    agent = researcher(
        [
            [call("record_entity", official_domain="acme.com")],
            [call("read_page", url="https://news.example/acme")],
            [call("record_entity", official_domain="acme.com", customer_link=link)],
            [call("record_evidence", events=[event])],
            [call("finish")],
        ],
        tmp_path,
    )
    await agent.identify("Acme", "UK", None)
    evidence = await agent.find_signals("Acme", "UK", agent.toolbox.entity)

    assert agent.toolbox.entity.customer_link.customer == "Globex Inc"  # the late link is kept
    assert len(evidence) == 1  # and the step went on to record evidence
