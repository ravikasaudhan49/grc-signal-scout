"""The whole run, in order:

identify every company (agent) -> merge rows that are one company -> gate (code) -> find signals (agent)
-> safety scan -> tier (code)
"""

import asyncio
import time
from collections.abc import AsyncIterator, Coroutine, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from app.agent.loop import find_signals, identify
from app.agent.tools import Budget, IdentityTools, SignalTools
from app.context import RunContext
from app.pipeline.crm import acquired_customers, match_crm, prove_matches
from app.pipeline.normalise import company_names, entity_domain, find_crm_account
from app.pipeline.tiering import Decision, decide_tier, identity_decision
from app.safety import drop_unsafe
from app.schemas import Claim, Company, Identity, Result, SignalType
from app.tracing import Trace


@dataclass
class Research:
    """One company (one or more input rows) and everything we know about it so far."""

    companies: list[Company]
    trace: Trace
    identity: Identity = field(default_factory=Identity)
    claims: list[Claim] = field(default_factory=list)
    open_issue: str | None = None  # why 'nothing found' cannot be trusted as Cold

    @property
    def lead(self) -> Company:
        return self.companies[0]


class Pipeline:
    def __init__(self, context: RunContext):
        self.context = context
        self.settings = context.settings
        self.log = context.log
        self.slots = asyncio.Semaphore(self.settings.max_concurrent_companies)

    async def run(self, groups: list[list[Company]]) -> list[Result]:
        identified = await run_all(self.identify(group) for group in groups)
        return await run_all(self.finish(company) for company in merge_same_company(identified))

    async def finish(self, research: Research) -> Result:
        """From a known company to its result, logged as soon as it is ready."""
        for twin in research.companies[1:]:
            self.log.write(twin.company_id, "same_company", name=research.lead.name)
        # The gate: a customer, or an unclear identity, needs no signal research.
        if identity_decision(research.lead.company_id, research.identity) is None:
            await self.find_signals(research)
        result = self.conclude(research, self.decide(research))
        self.log.write(research.lead.company_id, "result", **result.model_dump(mode="json"))
        return result

    async def identify(self, group: list[Company]) -> Research:
        lead, trace = group[0], Trace(group[0].company_id)
        share = self.settings.max_identity_share
        toolbox = IdentityTools(self.context, group, Budget(searches=share, pages=share), trace)
        hint = find_crm_account(lead.name, self.context.accounts)
        async with self.step("identity", trace):
            await identify(self.context, lead, hint.domain if hint and hint.domain else "none", toolbox)
        return Research(group, trace, self.check_identity(lead, toolbox))

    def check_identity(self, lead: Company, toolbox: IdentityTools) -> Identity:
        """Code's view of who the company is: its CRM matches, and the proof behind any customer link."""
        entity, link = toolbox.entity, toolbox.link
        if entity is None:
            return Identity()
        matches = match_crm(lead.name, entity, self.context.accounts)
        if link and self.safe([link], toolbox.trace):
            matches = prove_matches(matches, link, toolbox.pages[link.url].text, lead.name)
        return Identity(entity=entity, matches=matches)

    async def find_signals(self, research: Research) -> None:
        trace, entity = research.trace, research.identity.entity
        names = company_names(research.companies, entity)
        toolbox = SignalTools(self.context, names, self.signal_budget(trace), trace)
        async with self.step("signals", trace):
            await find_signals(self.context, research.lead, entity, toolbox)

        found = list(toolbox.claims.values())
        research.claims = self.safe(found, trace)
        research.open_issue = toolbox.open_issue()
        if len(research.claims) < len(found):
            research.open_issue = "some evidence contained suspicious text and was dropped"
        acquired = acquired_customers(research.claims, self.context.customers, research.lead.name)
        research.identity.matches += acquired

    def signal_budget(self, trace: Trace) -> Budget:
        """What step 1 left over, and always enough to cover every area, however many rows were merged."""
        return Budget(
            searches=max(self.settings.max_searches - trace.searches, len(SignalType)),
            pages=max(self.settings.max_pages - len(trace.urls_read), len(SignalType)),
        )

    @asynccontextmanager
    async def step(self, name: str, trace: Trace) -> AsyncIterator[None]:
        """One step of one company: waits for a free slot, then limits and measures its time. A failure
        is logged and ends this step only; whatever the agent had recorded by then is kept."""
        async with self.slots:
            self.log.write(trace.company_id, "start", step=name)
            started = time.monotonic()
            try:
                async with asyncio.timeout(self.settings.max_seconds_per_step):
                    yield
            except Exception as error:
                trace.errors += 1
                self.log.write(trace.company_id, "failed", step=name, error=explain(error))
            trace.seconds += time.monotonic() - started
            self.log.write(trace.company_id, "end", step=name, cost_usd=self.cost(trace))

    def decide(self, research: Research) -> Decision:
        trace, lead_id = research.trace, research.lead.company_id
        decision = decide_tier(lead_id, research.identity, research.claims, research.open_issue)
        decision.claims = self.safe(decision.claims, trace)
        if not decision.claims:
            trace.errors += 1
            self.log.write(lead_id, "nothing_to_cite")
        return decision

    def conclude(self, research: Research, decision: Decision) -> Result:
        trace = research.trace
        return Result(
            company_ids=[company.company_id for company in research.companies],
            website=entity_domain(research.identity.entity),
            tier=decision.tier,
            reason=decision.reason,
            claims=decision.claims,
            searches=trace.searches,
            pages_read=trace.pages_read,
            cost_usd=self.cost(trace),
            seconds=round(trace.seconds, 1),
        )

    def cost(self, trace: Trace) -> float:
        return self.settings.cost_usd(trace.input_tokens, trace.cached_tokens, trace.output_tokens)

    def safe(self, claims: list[Claim], trace: Trace) -> list[Claim]:
        return drop_unsafe(claims, trace, self.log)


def explain(error: Exception) -> str:
    """One readable sentence: the provider's own message when there is one."""
    if isinstance(error, TimeoutError):
        return "It took too long and was stopped."
    return getattr(error, "message", None) or f"{type(error).__name__}: {error}"


async def run_all[T](jobs: Iterable[Coroutine[Any, Any, T]]) -> list[T]:
    """Runs the jobs at the same time and returns their results in order. If one breaks, all stop."""
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(job) for job in jobs]
    return [task.result() for task in tasks]


def merge_same_company(identified: list[Research]) -> list[Research]:
    """Rows whose agents found the same official domain are one company, researched once from here on."""
    by_domain: dict[str, Research] = {}
    merged = []
    for research in identified:
        domain = entity_domain(research.identity.entity)
        if domain in by_domain:
            absorb(by_domain[domain], research)
            continue
        merged.append(research)
        if domain:
            by_domain[domain] = research
    return merged


def absorb(target: Research, other: Research) -> None:
    target.companies = target.companies + other.companies
    target.identity.matches += [m for m in other.identity.matches if m not in target.identity.matches]
    target.trace.absorb(other.trace)
