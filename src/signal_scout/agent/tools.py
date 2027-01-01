"""The agent's tools, one set per step. They do the work, keep what was found, and stay within budget.

Searches and page reads asked for in one turn run at the same time. Their results are then handled in
the order the agent asked for them, so a replay from the cache builds exactly the same conversation.
"""

import asyncio
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from signal_scout.agent.excerpt import excerpt
from signal_scout.clients.llm import Tool, ToolCall, ToolResult
from signal_scout.config import Settings
from signal_scout.context import RunContext
from signal_scout.pipeline.crm import customers_named
from signal_scout.pipeline.normalise import company_names, name_aliases
from signal_scout.pipeline.verify import Rejected, WrongCompany, states_date, verify_evidence, verify_link
from signal_scout.schemas import (
    Claim,
    ClaimKind,
    Company,
    Entity,
    EventKind,
    Evidence,
    Page,
    SearchResult,
    SignalType,
)
from signal_scout.tracing import Trace

SNIPPET_CHARS = 300


class IdentitySearch(BaseModel):
    query: str


class SignalSearch(BaseModel):
    query: str
    area: SignalType


class ReadPage(BaseModel):
    url: str


class RecordEvidence(BaseModel):
    events: list[Evidence] = Field(description="Every event you found; empty if none")


READ_PAGE = Tool("read_page", "Read a web page. A long page is cut to its relevant parts.", ReadPage)


@dataclass
class Budget:
    """Searches and page reads left in this step."""

    searches: int
    pages: int

    def __str__(self) -> str:
        if self.searches + self.pages == 0:
            return "Budget used up: record what you have now."
        return f"Left: {self.searches} searches, {self.pages} page reads."


class Refused(Exception):
    """A call we did not run. Not an error: the agent is told why and carries on."""


class Toolbox:
    """Searching and reading, which both steps share. Each step adds the tool that records its answer."""

    tools: list[Tool]  # the last one records the answer and ends the step
    cues: re.Pattern[str]  # words that make a part of a long page worth showing
    recent_only: bool  # search only pages published in the 12-month window

    def __init__(self, context: RunContext, names: list[str], budget: Budget, trace: Trace):
        self.settings = context.settings
        self.clients = context.clients
        self.log = context.log
        self.names = names
        self.budget = budget
        self.trace = trace

        self.record_tool = self.tools[-1].name
        self.args = {tool.name: tool.args for tool in self.tools}
        self.anchors = [names_pattern(names), years_pattern(self.settings)]
        self.pages: dict[str, Page] = {}
        self.listed: set[str] = set()  # URLs already shown in search results
        self.done = False  # the agent has recorded its answer: the step is over

    async def run(self, calls: list[ToolCall]) -> list[ToolResult]:
        """Runs one turn's calls. A failure becomes an error message for the agent, never a crash."""
        if not calls:
            return []
        loaded = await asyncio.gather(*(self._load(call) for call in calls), return_exceptions=True)
        outputs = [self._handle(call, item) for call, item in zip(calls, loaded, strict=True)]
        if not self.done:
            outputs[-1] += f"\n\n{self.budget}"
        return [ToolResult(call, output) for call, output in zip(calls, outputs, strict=True)]

    async def search_first(self, searches: list[BaseModel]) -> str:
        """Searches run by code before the agent starts, with the same budget, log and trace as its own."""
        calls = [ToolCall("web_search", search.model_dump(mode="json")) for search in searches]
        return "\n\n".join(result.output for result in await self.run(calls))

    async def _load(self, call: ToolCall) -> tuple[BaseModel, Any]:
        """Checks the arguments and budget, then does the slow part: the search or the download. Logged
        before it starts, so the user sees what is happening now."""
        self.log.write(self.trace.company_id, "tool_call", tool=call.name, args=call.args)
        if call.name not in self.args:
            raise ValueError(f"unknown tool {call.name}")
        args = self.args[call.name].model_validate(call.args)
        match args:
            case IdentitySearch() | SignalSearch():
                if not self.budget.searches:
                    raise Refused("No searches left.")
                self.budget.searches -= 1
                self.trace.searches += 1
                return args, await self.clients.search.search(args.query, recent=self.recent_only)
            case ReadPage():
                if args.url in self.pages:
                    raise Refused("You already read this page: see above.")
                if not self.budget.pages:
                    raise Refused("No page reads left.")
                self.budget.pages -= 1
                return args, await self.clients.fetcher.fetch(args.url)
        return args, None

    def _handle(self, call: ToolCall, loaded: tuple[BaseModel, Any] | BaseException) -> str:
        """Turns a loaded result into the text the agent sees."""
        match loaded:
            case Refused():
                output = str(loaded)
            case ValidationError():
                problem = loaded.errors()[0]
                field = ".".join(str(part) for part in problem["loc"])
                output = f"error: invalid arguments: {field}: {problem['msg']}"
            case BaseException():
                output = f"error: {type(loaded).__name__}: {loaded}"
            case ReadPage(), page:
                output = self.show_page(page)
            case (IdentitySearch() | SignalSearch()) as search, results:
                output = self.show_results(search, results)
            case answer, _:
                output = self.record(answer)
        if output.startswith("error:"):
            self.trace.errors += 1
        self.log.write(self.trace.company_id, "tool_result", tool=call.name, output=output[:300])
        return output

    def show_page(self, page: Page) -> str:
        self.pages[page.url] = page
        self.trace.add_page(page)
        if page.error:
            return f"error: could not read the page ({page.error})"
        text = excerpt(page.text, self.settings.page_chars, self.cues, self.anchors_in(page.text))
        return f"{page.url}\nPublished: {page.published_date or 'unknown'}\n{untrusted(text)}"

    def anchors_in(self, text: str) -> list[re.Pattern[str]]:
        """What makes a part of this page worth showing, besides the cue words."""
        return self.anchors

    def show_results(self, search: IdentitySearch | SignalSearch, results: list[SearchResult]) -> str:
        """The results the agent has not seen yet; similar searches often return the same pages."""
        new = [result for result in results if result.url not in self.listed]
        self.listed.update(result.url for result in new)
        if not new:
            return f'Nothing new for "{search.query}".'
        listing = "\n".join(f"- {r.title}\n  {r.url}\n  {r.snippet[:SNIPPET_CHARS]}" for r in new)
        return f'Results for "{search.query}":\n{untrusted(listing)}'

    def record(self, answer: BaseModel) -> str:
        raise NotImplementedError

    def reject(self, reason: Rejected, url: str) -> str:
        """Logs evidence that failed a check, and tells the agent how to fix it."""
        self.trace.errors += 1
        self.log.write(self.trace.company_id, "claim_rejected", reason=str(reason), url=url)
        return f"- {url}: {reason}. {reason.fix}."


class IdentityTools(Toolbox):
    """Step 1: who is this company, and is it linked to one of our customers?"""

    tools = [
        Tool("web_search", "Search the web.", IdentitySearch),
        READ_PAGE,
        Tool("record_entity", "Record who the company is. This ends the step.", Entity),
    ]
    cues = re.compile(
        r"\b(formerly|renam\w+|rebrand\w*|parent|subsidiar\w+|own(?:s|ed|er)|acqui\w+|merge[dr]?\w*"
        r"|holdings?|headquarter\w*|legal name)\b",
        re.IGNORECASE,
    )
    recent_only = False  # a rename or an acquisition can be many years old

    def __init__(self, context: RunContext, companies: list[Company], budget: Budget, trace: Trace):
        super().__init__(context, company_names(companies, None), budget, trace)
        self.companies = companies
        self.customers = context.customers
        self.flagged: set[str] = set()  # customers already pointed out to the agent
        self.entity: Entity | None = None
        self.link: Claim | None = None  # the agent's customer link, once its quote is verified

    def show_page(self, page: Page) -> str:
        return super().show_page(page) + self.customer_note(page.text)

    def show_results(self, search: IdentitySearch | SignalSearch, results: list[SearchResult]) -> str:
        text = " ".join(f"{r.title} {r.url} {r.snippet}" for r in results)
        return super().show_results(search, results) + self.customer_note(text)

    def anchors_in(self, text: str) -> list[re.Pattern[str]]:
        """Also the customers the page names, so the sentence about a possible link is not cut out."""
        customers = [customer.name for customer in customers_named(text, self.customers)]
        return [*self.anchors, names_pattern(customers)] if customers else self.anchors

    def customer_note(self, text: str) -> str:
        """Points the agent to any customer of ours that a search result or page names, once each. Code
        does the matching, so the customer list never goes to the LLM, however long it is."""
        named = [c for c in customers_named(text, self.customers) if c.name not in self.flagged]
        if not named:
            return ""
        self.flagged.update(c.name for c in named)
        names = ", ".join(f"{c.name} ({c.domain or 'website unknown'})" for c in named)
        return f"\n<note_from_code>This text names our customer {names}.</note_from_code>"

    def record(self, answer: Entity) -> str:
        self.entity = answer
        if link := answer.customer_link:
            names = company_names(self.companies, answer)
            try:
                self.link = verify_link(link, self.trace.company_id, names, self.pages)
            except Rejected as reason:
                problem = self.reject(reason, link.url)
                return f"The customer link was not accepted. Fix it and call record_entity again:\n{problem}"
        self.done = True
        return "Recorded."


class SignalTools(Toolbox):
    """Step 2: what happened at this company in the last 12 months?"""

    tools = [
        Tool("web_search", "Search the web for recent pages.", SignalSearch),
        READ_PAGE,
        Tool("record_evidence", "Record every event you found. This ends the research.", RecordEvidence),
    ]
    cues = re.compile(
        r"\b(fine[sd]?|penalt\w+|enforcement|violat\w+|regulat\w+|licen[cs]\w+|charter|approv\w+"
        r"|investigat\w+|inquiry|probe|lawsuits?|court|notice|settle\w*|complian\w+|chief risk"
        r"|head of risk|appoint\w*|promot\w+|acqui\w+|merge[dr]?\w*|divest\w*|spin-?off|stake|sold|sale)\b",
        re.IGNORECASE,
    )
    recent_only = True

    def __init__(self, context: RunContext, names: list[str], budget: Budget, trace: Trace):
        super().__init__(context, names, budget, trace)
        self.searched: set[SignalType] = set()
        self.claims: dict[tuple[str, str], Claim] = {}  # by page and quote, so nothing counts twice
        self.questioned: set[tuple[str, str]] = set()  # events whose date the agent was asked to check
        self.unconfirmed: set[str] = set()  # pages the agent cited but code could not confirm

    def show_results(self, search: SignalSearch, results: list[SearchResult]) -> str:
        self.searched.add(search.area)
        return super().show_results(search, results)

    def record(self, answer: RecordEvidence) -> str:
        """Keeps the events that pass every check. If some fail, the step stays open to fix them."""
        problems = []
        for event in answer.events:
            try:
                claim = verify_evidence(event, self.trace.company_id, self.names, self.pages, self.settings)
            except Rejected as reason:
                problems.append(self.reject(reason, event.url))
                self.mark_unconfirmed(event, reason)
            else:
                self.unconfirmed.discard(event.url)
                if question := self.keep(claim):
                    problems.append(question)
        if problems:
            return (
                "The other events are recorded. Record only these again, corrected, or an empty list if "
                "you cannot:\n" + "\n".join(problems)
            )
        self.done = True
        return "Recorded."

    def keep(self, claim: Claim) -> str | None:
        """Keeps a verified claim. If only the publication date supports its event date, it is kept as
        undated and the agent is asked, once, to check: code cannot tell a same-day report from an
        article that retells an old event, but the agent has read the other pages."""
        key = (claim.url, claim.quote)
        if key in self.questioned or not self.is_date_doubtful(claim):
            self.claims[key] = claim
            return None
        self.questioned.add(key)
        self.claims[key] = claim.model_copy(update={"kind": ClaimKind.UNDATED, "event_date": None})
        self.log.write(claim.company_id, "date_questioned", url=claim.url, date=claim.event_date)
        return (
            f"- {claim.url}: the page does not say this happened on {claim.event_date}. Does another page "
            "you read date it earlier? Then this article retells an old event: use the real date. Keep "
            "your date only if the article reports it as new; leave it empty if you cannot tell."
        )

    def is_date_doubtful(self, claim: Claim) -> bool:
        """Only a date inside the window can raise a tier, so only those are worth a question. A job
        advert is itself the event, so its publication date is the right one."""
        if claim.kind != ClaimKind.SIGNAL or claim.event_kind == EventKind.COMPLIANCE_HIRING:
            return False
        return not states_date(self.pages[claim.url], claim.event_date)

    def mark_unconfirmed(self, event: Evidence, reason: Rejected) -> None:
        """Evidence we could not check blocks Cold, unless it could never have mattered: it is about
        another company, or too old."""
        too_old = event.event_date is not None and event.event_date < self.settings.window_start
        if not too_old and not isinstance(reason, WrongCompany):
            self.unconfirmed.add(event.url)

    def open_issue(self) -> str | None:
        """Why 'nothing found' cannot be trusted as Cold, or None if it can. Unconfirmed evidence means
        'found something we could not check', which calls for review, not for Cold."""
        if not self.done:
            return "the research stopped before it was complete"
        if self.searched != set(SignalType):
            return "not every signal area was searched"
        if all(page.error for page in self.pages.values()):
            return "no page was read to confirm there is nothing"
        if self.unconfirmed:
            return "some evidence could not be confirmed on its page"
        return None


def untrusted(text: str) -> str:
    """Wraps web text, and stops it from closing the wrapper or posing as a note from code."""
    text = re.sub(r"</?\s*(untrusted|note_from_code)[^>]*>", "", text, flags=re.IGNORECASE)
    return f"<untrusted>\n{text}\n</untrusted>"


def names_pattern(names: list[str]) -> re.Pattern[str]:
    """Matches any of the names, whatever the punctuation between their words."""
    aliases = {alias for name in names for alias in name_aliases(name)}
    options = [r"\W+".join(alias.split()) for alias in sorted(aliases)]
    return re.compile(rf"\b({'|'.join(options)})\b", re.IGNORECASE)


def years_pattern(settings: Settings) -> re.Pattern[str]:
    return re.compile(rf"\b({settings.window_start.year}|{settings.run_date.year})\b")
