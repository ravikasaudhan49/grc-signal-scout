"""The whole run, in order:

identify every company (agent) -> merge rows that are one company -> gate (code) -> find signals (agent)
-> safety scan -> tier (code)
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from lead_agent.agent.loop import find_signals, identify
from lead_agent.agent.tools import Budget, IdentityTools, SignalTools
from lead_agent.context import RunContext
from lead_agent.pipeline.crm import acquired_customers, match_crm, prove_matches
from lead_agent.pipeline.normalise import company_names, entity_domain, find_crm_account
from lead_agent.pipeline.tiering import Decision, decide_tier, identity_decision, own_accounts
from lead_agent.safety import drop_unsafe, find_injection
from lead_agent.schemas import Claim, Company, Identity, SignalType
from lead_agent.tracing import Trace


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

    async def run(self, groups: list[list[Company]]) -> list[tuple[Research, Decision]]:
        identified = await asyncio.gather(*(self.identify(group) for group in groups))
        companies = merge_same_company(identified)
        # The gate: a customer, or an unclear identity, needs no signal research.
        leads = [r for r in companies if identity_decision(r.lead.company_id, r.identity) is None]
        await asyncio.gather(*(self.find_signals(lead) for lead in leads))
        return [(research, self.decide(research)) for research in companies]

    async def identify(self, group: list[Company]) -> Research:
        lead, trace = group[0], Trace(group[0].company_id)
        share = self.settings.max_identity_share
        toolbox = IdentityTools(self.context, group, Budget(searches=share, pages=share), trace)
        hint = find_crm_account(lead.name, self.context.accounts)
        async with self.step("identity", trace):
            await identify(self.context, lead, hint.domain if hint else "none", toolbox)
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
                reason = f"{type(error).__name__}: {error}"
                self.log.write(trace.company_id, "failed", step=name, error=reason)
            trace.seconds += time.monotonic() - started
            totals = {"tokens": trace.tokens, "seconds": round(trace.seconds, 1)}
            self.log.write(trace.company_id, "end", step=name, **totals)

    def decide(self, research: Research) -> Decision:
        trace, lead_id = research.trace, research.lead.company_id
        decision = decide_tier(lead_id, research.identity, research.claims, research.open_issue)
        decision.claims = self.safe(decision.claims, trace)
        decision.reason += self.crm_note(research)
        if not decision.claims:
            trace.errors += 1
            self.log.write(lead_id, "nothing_to_cite")
        self.log.write(lead_id, "decision", tier=decision.tier, reason=decision.reason)
        return decision

    def crm_note(self, research: Research) -> str:
        """The CRM note, added to the reason by code after the tier is set, and only if it scans clean."""
        for account in own_accounts(research.identity):
            if not account.notes:
                continue
            phrase = find_injection(account.notes)
            if phrase is None:
                return f" CRM note: {account.notes}"
            research.trace.errors += 1
            self.log.write(
                research.lead.company_id, "unsafe_note_skipped", account=account.account_name, phrase=phrase
            )
        return ""

    def safe(self, claims: list[Claim], trace: Trace) -> list[Claim]:
        return drop_unsafe(claims, trace, self.log)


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
