"""The agent's tools. Each one checks its budget, does the work, and keeps what it found.

Everything the agent records here is a candidate. Nothing is trusted until verify.py checks it.
"""

from pydantic import BaseModel, Field, ValidationError

from lead_agent.clients.fetcher import Fetcher
from lead_agent.clients.llm import Tool, ToolCall
from lead_agent.clients.search import SearchClient
from lead_agent.config import Settings
from lead_agent.pipeline.crm import customers_named
from lead_agent.pipeline.verify import Rejected, quote_on_page
from lead_agent.schemas import CrmAccount, Entity, Evidence, Page, Purpose, SearchResult
from lead_agent.tracing import RunLog, Trace

SNIPPET_CHARS = 300

# Run by code before step 2, the same for every company, so each signal area is always searched.
BASELINE_QUERIES = {
    Purpose.REGULATORY: "{name} {country} regulator fine penalty enforcement action",
    Purpose.HIRING: "{name} appoints chief compliance officer head of risk",
    Purpose.MA: "{name} acquisition merger acquires",
}
# Run by code before step 1: renames, parents and subsidiaries are how a company links to a customer.
# A fixed number of searches, however many customers the CRM has.
IDENTITY_QUERIES = [
    "{name} formerly known as renamed",
    "{name} parent company subsidiaries acquisitions",
]


class WebSearch(BaseModel):
    query: str
    purpose: Purpose = Field(description="Which part of the research this search is for")


class ReadPage(BaseModel):
    url: str
    offset: int = Field(0, description="Where to continue reading a long page, from the previous chunk")


class RecordEvidence(BaseModel):
    events: list[Evidence] = Field(description="Every event you found, recorded together in one call")


class Finish(BaseModel):
    pass


TOOLS = [
    Tool("web_search", "Search the web. Returns titles, URLs, dates and snippets.", WebSearch),
    Tool("read_page", "Read a web page as plain text, one chunk at a time.", ReadPage),
    Tool("record_entity", "Record who the company is. Call once, at the end of step 1.", Entity),
    Tool("record_evidence", "Record the events you found on pages you have read.", RecordEvidence),
    Tool("finish", "Call when your research is complete.", Finish),
]
ARGS = {tool.name: tool.args for tool in TOOLS}


class Toolbox:
    def __init__(
        self,
        search: SearchClient,
        fetcher: Fetcher,
        settings: Settings,
        trace: Trace,
        log: RunLog,
        customers: list[CrmAccount],
    ):
        self.search = search
        self.fetcher = fetcher
        self.settings = settings
        self.trace = trace
        self.log = log
        self.customers = customers

        self.entity: Entity | None = None
        self.evidence: list[Evidence] = []
        self.pages: dict[str, Page] = {}
        self.searched: set[Purpose] = set()
        self.identity_searches_made = 0
        self.page_reads = 0
        self.unconfirmed: set[str] = set()  # pages the agent cited but code could not confirm
        self.flagged: set[str] = set()  # customers already pointed out to the agent
        self.step = "identity"  # set by the agent loop; customer links are only looked for in step 1
        self.done = False  # set by record_entity or finish: the current step is over

    async def run(self, call: ToolCall) -> str:
        """Runs one tool call. A failure becomes an error message for the agent, never a crash."""
        self.log.write(self.trace.company_id, "tool_call", tool=call.name, args=call.args)
        try:
            output = await self._dispatch(call)
        except ValidationError as error:
            output = f"error: invalid arguments: {error.errors()[0]['msg']}"
        except Exception as error:  # one bad page or search must never stop the run
            output = f"error: {type(error).__name__}: {error}"
        if output.startswith("error:"):
            self.trace.errors += 1
        self.log.write(self.trace.company_id, "tool_result", tool=call.name, output=output[:300])
        return output

    async def identity_searches(self, name: str) -> str:
        return await self.search_all(
            [(query.format(name=name), Purpose.IDENTITY) for query in IDENTITY_QUERIES]
        )

    async def baseline_searches(self, name: str, country: str) -> str:
        queries = [(t.format(name=name, country=country), purpose) for purpose, t in BASELINE_QUERIES.items()]
        return await self.search_all(queries)

    async def search_all(self, queries: list[tuple[str, Purpose]]) -> str:
        """Searches run by code, through the same tool as the agent's (same budget, log and trace)."""
        calls = [ToolCall("web_search", {"query": query, "purpose": purpose}) for query, purpose in queries]
        return "\n\n".join([await self.run(call) for call in calls])

    async def _dispatch(self, call: ToolCall) -> str:
        if call.name not in ARGS:
            return f"error: unknown tool {call.name}"
        args = ARGS[call.name].model_validate(call.args)
        match args:
            case WebSearch():
                return await self.web_search(args)
            case ReadPage():
                return await self.read_page(args)
            case Entity():
                return self.record_entity(args)
            case RecordEvidence():
                return self.record_evidence(args)
            case Finish():
                self.done = True
                return "Done."
        raise AssertionError(f"no handler for {call.name}")

    async def web_search(self, args: WebSearch) -> str:
        if self.trace.searches >= self.settings.max_searches:
            return "Search budget used up. Record what you have, then call finish."
        if args.purpose == Purpose.IDENTITY:
            if self.identity_searches_made >= self.settings.max_identity_searches:
                return "Identity search budget used up. Call record_entity with what you know."
            self.identity_searches_made += 1
        self.trace.searches += 1
        results = await self.search.search(args.query, recent=args.purpose != Purpose.IDENTITY)
        self.searched.add(args.purpose)
        text = " ".join(f"{r.title} {r.url} {r.snippet}" for r in results)
        return format_results(args.query, results) + self.customer_note(text)

    def record_entity(self, entity: Entity) -> str:
        self.entity = entity
        link = entity.customer_link
        if link and (problem := self.problem_with(link.url, link.quote)):
            return (
                f"Recorded, but the link evidence failed: {problem}. "
                f"{how_to_fix(problem)}, then call record_entity again."
            )
        if self.step != "identity":  # a late correction, e.g. a customer link found while researching signals
            return "Recorded. Carry on with the signal research, then call finish."
        self.done = True
        return "Recorded."

    def record_evidence(self, args: RecordEvidence) -> str:
        """Keeps the events whose quote is on a page read in this run, and tells the agent about the
        rest while it can still fix them. Code checks everything again at the end."""
        problems = []
        for event in args.events:
            if problem := self.problem_with(event.url, event.quote):
                problems.append(f"- {event.url}: {problem}. {how_to_fix(problem)}.")
                self.mark_unconfirmed(event)
            else:
                self.evidence.append(event)
                self.unconfirmed.discard(event.url)
        reply = f"Recorded {len(args.events) - len(problems)} events."
        if problems:
            reply += " Not recorded, record these again once fixed:\n" + "\n".join(problems)
        return reply

    def mark_unconfirmed(self, event: Evidence) -> None:
        """Evidence we could not check blocks Cold, unless it is too old to matter anyway."""
        if event.event_date is None or event.event_date >= self.settings.window_start:
            self.unconfirmed.add(event.url)

    def problem_with(self, url: str, quote: str) -> str | None:
        try:
            quote_on_page(url, quote, self.pages)
        except Rejected as reason:
            return str(reason)
        return None

    async def read_page(self, args: ReadPage) -> str:
        if self.page_reads >= self.settings.max_pages:
            return "Page budget used up. Record what you have, then call finish."
        self.page_reads += 1
        page = self.pages.get(args.url)
        if page is None:
            page = await self.fetcher.fetch(args.url)
            self.pages[args.url] = page
            self.trace.add_url(args.url)
            if not page.error:
                self.trace.pages_read += 1
        if page.error:
            return f"error: could not read the page ({page.error})"
        return format_chunk(page, args.offset, self.settings.page_chunk_chars) + self.customer_note(page.text)

    def customer_note(self, text: str) -> str:
        """During step 1, points the agent to any customer of ours that a search result or page names,
        once per customer. Code does the matching, so the customer list never goes to the LLM."""
        if self.step != "identity":
            return ""
        named = [c for c in customers_named(text, self.customers) if c.account_name not in self.flagged]
        if not named:
            return ""
        self.flagged.update(c.account_name for c in named)
        names = ", ".join(f"{c.account_name} ({c.domain})" for c in named)
        return f"\n\n<note_from_code>This text names our customer {names}.</note_from_code>"


def how_to_fix(problem: str) -> str:
    if problem.startswith("page could not be read"):
        return "That page is blocked: find another page that reports the same thing and read it"
    return "Read the page with read_page and copy the quote exactly from it"


def untrusted(text: str, tag: str) -> str:
    """Stops web text from closing our wrapper tag, or from posing as a note from code."""
    for fake in (f"</{tag}>", "<note_from_code>", "</note_from_code>"):
        text = text.replace(fake, "")
    return text


def format_results(query: str, results: list[SearchResult]) -> str:
    if not results:
        return f'No results for "{query}".'
    lines = []
    for number, result in enumerate(results, 1):
        lines += [
            f"{number}. {result.title}",
            f"   {result.url}",
            f"   {result.snippet[:SNIPPET_CHARS]}",
        ]
    body = untrusted("\n".join(lines), "untrusted_search_results")
    return f'Results for "{query}":\n<untrusted_search_results>\n{body}\n</untrusted_search_results>'


def format_chunk(page: Page, offset: int, size: int) -> str:
    total = len(page.text)
    end = min(offset + size, total)
    body = untrusted(page.text[offset:end], "untrusted_page")
    header = (
        f'<untrusted_page url="{page.url}" published="{page.published_date or "unknown"}" '
        f'chars="{offset}-{end} of {total}">'
    )
    more = f"\nMore text follows: call read_page with offset={end}." if end < total else ""
    return f"{header}\n{body}\n</untrusted_page>{more}"
