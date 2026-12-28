"""Runs each company: agent identity step -> gate (code) -> agent signal step -> verify -> safety -> tier."""

import asyncio
import time
from dataclasses import dataclass

from lead_agent.agent.loop import Researcher
from lead_agent.agent.tools import Toolbox
from lead_agent.clients.fetcher import Fetcher
from lead_agent.clients.llm import LLMClient
from lead_agent.clients.search import SearchClient
from lead_agent.config import Settings
from lead_agent.pipeline.crm import customers_named, match_crm
from lead_agent.pipeline.normalise import entity_domain, find_crm_account
from lead_agent.pipeline.tiering import Decision, decide_tier, identity_decision, own_accounts
from lead_agent.pipeline.verify import Rejected, WrongCompany, verify_evidence, verify_link
from lead_agent.safety import drop_unsafe, find_injection
from lead_agent.schemas import (
    Claim,
    ClaimKind,
    Company,
    CrmAccount,
    CrmMatch,
    CrmStatus,
    Entity,
    EventKind,
    Evidence,
    Identity,
    Link,
    Purpose,
    Relation,
    SignalType,
)
from lead_agent.tracing import RunLog, Trace

SIGNAL_AREAS = {Purpose(area) for area in SignalType}


@dataclass
class Clients:
    llm: LLMClient
    search: SearchClient
    fetcher: Fetcher


@dataclass
class Research:
    """One company (one or more input rows), after verification and the safety pass."""

    companies: list[Company]
    identity: Identity
    claims: list[Claim]
    searched: set[Purpose]
    failed: bool
    unsafe_dropped: int
    unconfirmed: int  # evidence the agent cited that code could not confirm
    signal_pages_read: int  # pages read while looking for signals (identity pages do not count)
    trace: Trace

    @property
    def open_issue(self) -> str | None:
        """Why 'nothing found' cannot be trusted as Cold, or None if it can. Unconfirmed evidence means
        'found something we could not check', which calls for review, not for Cold."""
        if self.failed:
            return "the research run failed or timed out"
        if not self.searched >= SIGNAL_AREAS:
            return "not every signal area was searched"
        if not self.signal_pages_read:
            return "no page was read to confirm there is nothing"
        if self.unsafe_dropped:
            return "some evidence contained suspicious text and was dropped"
        if self.unconfirmed:
            return "some evidence could not be confirmed on its page"
        return None


async def research_all(
    groups: list[list[Company]], accounts: list[CrmAccount], clients: Clients, settings: Settings, log: RunLog
) -> list[Research]:
    limit = asyncio.Semaphore(settings.max_concurrent_companies)

    async def research_one(group: list[Company]) -> Research:
        async with limit:
            return await research_group(group, accounts, clients, settings, log)

    return await asyncio.gather(*(research_one(group) for group in groups))


async def research_group(
    group: list[Company], accounts: list[CrmAccount], clients: Clients, settings: Settings, log: RunLog
) -> Research:
    company = group[0]
    trace = Trace(company.company_id)
    customers = [account for account in accounts if account.status == CrmStatus.CUSTOMER]
    toolbox = Toolbox(clients.search, clients.fetcher, settings, trace, log, customers)
    researcher = Researcher(clients.llm, toolbox, settings)
    identity, failed, signal_pages_read = Identity(), False, 0
    started = time.monotonic()
    log.write(company.company_id, "start", rows=[c.company_id for c in group], name=company.name)
    try:
        async with asyncio.timeout(settings.max_seconds_per_company):
            identity = await identify(group, researcher, accounts, toolbox)
            # The gate: a customer, or an unclear identity, needs no signal research.
            if identity_decision(company.company_id, identity) is None:
                pages_before = trace.pages_read
                await researcher.find_signals(company.name, company.country, identity.entity)
                signal_pages_read = trace.pages_read - pages_before
                if toolbox.entity is not identity.entity:  # the agent revised who the company is
                    identity = check_identity(group, toolbox.entity, accounts, toolbox)
    except Exception as error:  # a failed or timed-out company must not stop the others
        failed = True
        trace.errors += 1
        log.write(company.company_id, "failed", error=f"{type(error).__name__}: {error}")

    names = company_names(group, identity.entity)
    claims = verified_claims(toolbox.evidence, company.company_id, names, toolbox, settings)
    safe = drop_unsafe(claims, trace, log)
    if identity.link is None and (link := acquired_customer(safe, accounts, company.name)):
        identity = identity.model_copy(update={"link": link, "matches": [*identity.matches, link.match]})
    trace.seconds = round(time.monotonic() - started + trace.replayed_seconds, 1)
    log.write(company.company_id, "end", seconds=trace.seconds, tokens=trace.tokens, claims=len(safe))
    return Research(
        companies=group,
        identity=identity,
        claims=safe,
        searched=toolbox.searched,
        failed=failed,
        unsafe_dropped=len(claims) - len(safe),
        unconfirmed=len(toolbox.unconfirmed),
        signal_pages_read=signal_pages_read,
        trace=trace,
    )


async def identify(
    group: list[Company], researcher: Researcher, accounts: list[CrmAccount], toolbox: Toolbox
) -> Identity:
    company = group[0]
    hint = find_crm_account(company.name, accounts)
    entity = await researcher.identify(company.name, company.country, hint.domain if hint else None)
    return check_identity(group, entity, accounts, toolbox)


def check_identity(
    group: list[Company], entity: Entity | None, accounts: list[CrmAccount], toolbox: Toolbox
) -> Identity:
    """Code's view of who the company is: its CRM matches and any verified customer link."""
    if entity is None:
        return Identity()
    matches = match_crm(group[0].name, entity, accounts)
    return Identity(entity=entity, matches=matches, link=verified_link(group, entity, matches, toolbox))


def verified_link(
    group: list[Company], entity: Entity, matches: list[CrmMatch], toolbox: Toolbox
) -> Link | None:
    """The first indirect customer link whose evidence passes verification and the safety scan."""
    names = company_names(group, entity)
    for match in matches:
        if match.account.status != CrmStatus.CUSTOMER or match.relation in (
            Relation.SELF,
            Relation.NAME_ONLY,
        ):
            continue
        try:
            claim = verify_link(entity, group[0].company_id, names, match, toolbox.pages)
        except Rejected as reason:
            url = entity.customer_link.url if entity.customer_link else ""
            reject(toolbox, f"link to {match.account.account_name}: {reason}", url)
            continue
        if drop_unsafe([claim], toolbox.trace, toolbox.log):
            return Link(match=match, claim=claim)
    return None


def acquired_customer(claims: list[Claim], accounts: list[CrmAccount], name: str) -> Link | None:
    """A verified completed acquisition whose quote names one of our customers links the company to that
    customer, whatever the agent recorded as its identity. Plain code on checked evidence."""
    customers = [account for account in accounts if account.status == CrmStatus.CUSTOMER]
    for claim in claims:
        if claim.event_kind != EventKind.ACQUISITION_COMPLETED:
            continue
        for account in customers_named(claim.quote, customers):
            link_claim = claim.model_copy(
                update={
                    "kind": ClaimKind.LINK,
                    "claim": f"A public source shows {name} completed an acquisition involving our "
                    f"customer {account.account_name}.",
                }
            )
            return Link(match=CrmMatch(account=account, relation=Relation.ACQUISITION), claim=link_claim)
    return None


def verified_claims(
    evidence: list[Evidence], company_id: str, names: list[str], toolbox: Toolbox, settings: Settings
) -> list[Claim]:
    claims: dict[tuple[str, str], Claim] = {}
    for item in evidence:
        try:
            claim = verify_evidence(item, company_id, names, toolbox.pages, settings)
        except Rejected as reason:
            reject(toolbox, str(reason), item.url)
            if not isinstance(reason, WrongCompany):
                toolbox.mark_unconfirmed(item)
            continue
        claims.setdefault((claim.url, claim.quote), claim)
    return list(claims.values())


def reject(toolbox: Toolbox, reason: str, url: str) -> None:
    toolbox.trace.errors += 1
    toolbox.log.write(toolbox.trace.company_id, "claim_rejected", reason=reason, url=url)


def company_names(group: list[Company], entity: Entity | None) -> list[str]:
    names = [company.name for company in group]
    if entity:
        names += entity.legal_names + entity.former_names
    if domain := entity_domain(entity):  # razorpay.com -> "razorpay": pages often use the short brand
        names.append(domain.split(".")[0])
    return names


def merge_same_company(results: list[Research]) -> list[Research]:
    """Pass 2 of dedupe: rows whose agents found the same official domain are one company."""
    by_domain: dict[str, Research] = {}
    merged = []
    for research in results:
        domain = entity_domain(research.identity.entity)
        if domain in by_domain:
            absorb(by_domain[domain], research)
            continue
        merged.append(research)
        if domain:
            by_domain[domain] = research
    return merged


def absorb(target: Research, other: Research) -> None:
    target.companies += other.companies
    seen = {(c.url, c.quote) for c in target.claims}
    target.claims += [c for c in other.claims if (c.url, c.quote) not in seen]
    target.identity.matches += [m for m in other.identity.matches if m not in target.identity.matches]
    target.identity.link = target.identity.link or other.identity.link
    target.searched |= other.searched
    target.failed = target.failed or other.failed
    target.unsafe_dropped += other.unsafe_dropped
    target.unconfirmed += other.unconfirmed
    target.signal_pages_read += other.signal_pages_read
    target.trace.absorb(other.trace)


def decide(research: Research, log: RunLog) -> Decision:
    lead_id = research.companies[0].company_id
    decision = decide_tier(lead_id, research.identity, research.claims, research.open_issue)
    decision.claims = drop_unsafe(decision.claims, research.trace, log)
    decision.reason += crm_note(research, log)
    log.write(lead_id, "decision", tier=decision.tier, reason=decision.reason)
    return decision


def crm_note(research: Research, log: RunLog) -> str:
    """The CRM note, added to the reason by code after the tier is set, and only if it scans clean."""
    for account in own_accounts(research.identity):
        if not account.notes:
            continue
        if phrase := find_injection(account.notes):
            research.trace.errors += 1
            log.write(
                research.trace.company_id, "unsafe_note_skipped", account=account.account_name, phrase=phrase
            )
            continue
        return f" CRM note: {account.notes}"
    return ""
