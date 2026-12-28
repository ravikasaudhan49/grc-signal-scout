"""The tier rules, as pure functions. No LLM here: injected text can never choose a tier.

Rules are checked in order and the first match wins (see DESIGN.md). Every decision cites the
claims behind it.
"""

import re
from dataclasses import dataclass

from lead_agent.pipeline.crm import crm_claim
from lead_agent.pipeline.normalise import entity_domain, normalise_domain
from lead_agent.schemas import (
    Claim,
    ClaimKind,
    CrmAccount,
    CrmStatus,
    EventKind,
    Identity,
    Relation,
    SignalType,
    Tier,
)

REGULATORY, HIRING, MA = SignalType.REGULATORY, SignalType.HIRING, SignalType.MA
# Each event kind's area, and whether it is strong. The agent only says what happened; the meaning of
# each kind is explained to it in prompts/signals.md (a test keeps the two in step).
EVENT_KINDS: dict[EventKind, tuple[SignalType, bool]] = {
    EventKind.ENFORCEMENT: (REGULATORY, True),
    EventKind.LICENCE_GRANTED: (REGULATORY, True),
    EventKind.INVESTIGATION: (REGULATORY, False),
    EventKind.SENIOR_COMPLIANCE_HIRE: (HIRING, True),
    EventKind.COMPLIANCE_HIRING: (HIRING, False),
    EventKind.ACQUISITION_COMPLETED: (MA, True),
    EventKind.DEAL_ANNOUNCED: (MA, False),
    EventKind.DIVESTITURE: (MA, False),
}
# Government websites (sec.gov, sebi.gov.in, gov.uk, gouv.fr, europa.eu ...) are primary sources.
GOVERNMENT_SITE = re.compile(r"((^|\.)(gov|gouv|gob|go)(\.[a-z]{2})?|(^|\.)europa\.eu)$")
# Sources trusted on their own for a strong signal: regulators and stock exchanges outside .gov, and
# news outlets with their own newsrooms and editors, for the markets in our input (UK, US, India).
# A judgment about sources, never about companies; edit it to fit the markets you sell into.
# fmt: off
TRUSTED_SITES = {
    "fca.org.uk", "bankofengland.co.uk", "finra.org", "rbi.org.in", "nseindia.com", "bseindia.com",
    "reuters.com", "bloomberg.com", "ft.com", "wsj.com", "apnews.com", "bbc.co.uk", "bbc.com",
    "theguardian.com", "nytimes.com", "cnbc.com", "economist.com",
    "economictimes.com", "economictimes.indiatimes.com", "business-standard.com", "livemint.com",
    "thehindubusinessline.com", "moneycontrol.com", "financialexpress.com",
}
# fmt: on
SAME_EVENT_DAYS = 7  # two pages report the same event if kind matches and dates are this close


@dataclass
class Decision:
    tier: Tier
    reason: str
    claims: list[Claim]


def decide_tier(company_id: str, identity: Identity, claims: list[Claim], open_issue: str | None) -> Decision:
    """`open_issue` says why the research cannot prove 'nothing found' (None if it can).
    Only research without an open issue can make a company Cold."""
    decision = identity_decision(company_id, identity) or signal_decision(
        company_id, identity, claims, open_issue
    )
    if decision.tier == Tier.COLD and not decision.claims:
        return Decision(Tier.NEEDS_REVIEW, "No verifiable evidence found.", [])
    return decision


def identity_decision(company_id: str, identity: Identity) -> Decision | None:
    """Rules 1 and 5: decided by who the company is, before any signal research.
    None means identity is settled and signal research should run."""
    customers = [m for m in identity.matches if m.account.status == CrmStatus.CUSTOMER]
    for match in customers:
        if match.relation == Relation.SELF:
            account = match.account
            return Decision(
                Tier.DISQUALIFIED,
                f"Existing customer: {account.account_name} is a Customer in our CRM.",
                [crm_claim(company_id, account)],
            )
    if identity.link:
        account = identity.link.match.account
        relation = identity.link.match.relation.value.replace("_", " ")
        return Decision(
            Tier.DISQUALIFIED,
            f"Linked to existing customer {account.account_name} ({relation}).",
            [crm_claim(company_id, account), identity.link.claim],
        )

    own = own_crm_claims(company_id, identity)
    if identity.entity is None:
        return Decision(Tier.NEEDS_REVIEW, "Could not establish who the company is.", own)
    if identity.entity.ambiguous:
        return Decision(Tier.NEEDS_REVIEW, "Ambiguous name: could not tell which company is meant.", own)
    if customers:
        account = customers[0].account
        return Decision(
            Tier.NEEDS_REVIEW,
            f"Possible link to existing customer {account.account_name} could not be verified.",
            [crm_claim(company_id, account)],
        )
    return None


def signal_decision(
    company_id: str, identity: Identity, claims: list[Claim], open_issue: str | None
) -> Decision:
    """Rules 6 to 9: decided by the verified events."""
    signals = of_kind(claims, ClaimKind.SIGNAL)
    undated = of_kind(claims, ClaimKind.UNDATED)
    latest_context = sorted(of_kind(claims, ClaimKind.CONTEXT), key=lambda c: c.event_date)[-1:]
    own = own_crm_claims(company_id, identity)

    own_domain = entity_domain(identity.entity)
    strong = [c for c in signals if is_strong(c) and is_confirmed(c, signals, own_domain)]
    weak_areas = {area(c) for c in signals if c not in strong}
    single_source = [c for c in signals if is_strong(c) and c not in strong]
    if strong or len(weak_areas) >= 2:
        decision = Decision(Tier.HOT, f"Recent signals: {describe(signals)}.", signals)
    elif single_source:
        reason = f"Strong signal from one less-known source, so not Hot until confirmed: {describe(signals)}."
        decision = Decision(Tier.WARM, reason, signals)
    elif signals:
        decision = Decision(Tier.WARM, f"Weak signals only: {describe(signals)}.", signals)
    elif undated:
        decision = Decision(
            Tier.NEEDS_REVIEW, f"Found {describe(undated)}; the date is not on the page.", undated + own
        )
    elif open_issue is None:
        reason = "No regulatory, hiring or M&A event in the last 12 months."
        if latest_context:
            reason += f" Most recent found: {describe(latest_context)}."
        decision = Decision(Tier.COLD, reason, own + latest_context)
    else:
        decision = Decision(
            Tier.NEEDS_REVIEW, f"No recent signal found, but {open_issue}.", own + latest_context
        )

    if any(account.status == CrmStatus.CHURNED for account in own_accounts(identity)):
        decision.reason += " Churned customer: a win-back opportunity."
        decision.claims += [c for c in own if c not in decision.claims]
    return decision


def is_confirmed(claim: Claim, signals: list[Claim], own_domain: str | None) -> bool:
    """A strong signal counts only if it comes from the company's own website, a government website or
    another trusted source, or a second website reports the same kind of event within a few days.
    One page on an unknown site can be wrong; a wrong Hot is costly."""
    site = normalise_domain(claim.url)
    if own_domain and on_site(site, own_domain):
        return True
    if GOVERNMENT_SITE.search(site) or any(on_site(site, trusted) for trusted in TRUSTED_SITES):
        return True
    return any(
        other.event_kind == claim.event_kind
        and normalise_domain(other.url) != site
        and abs((other.event_date - claim.event_date).days) <= SAME_EVENT_DAYS
        for other in signals
    )


def area(claim: Claim) -> SignalType:
    return EVENT_KINDS[claim.event_kind][0]


def is_strong(claim: Claim) -> bool:
    return EVENT_KINDS[claim.event_kind][1]


def on_site(site: str, domain: str) -> bool:
    """'m.economictimes.com' is on 'economictimes.com'."""
    return site == domain or site.endswith(f".{domain}")


def own_accounts(identity: Identity) -> list[CrmAccount]:
    return [m.account for m in identity.matches if m.relation == Relation.SELF]


def own_crm_claims(company_id: str, identity: Identity) -> list[Claim]:
    return [crm_claim(company_id, account) for account in own_accounts(identity)]


def of_kind(claims: list[Claim], kind: ClaimKind) -> list[Claim]:
    return [c for c in claims if c.kind == kind]


def describe(claims: list[Claim]) -> str:
    """'fine (2026-03-12), completed acquisition (2026-06-02)'. Each event once, even if several
    claims back it."""
    labels = (
        f"{c.event_kind.value.replace('_', ' ')} ({c.event_date or 'date unknown'})"
        for c in sorted(claims, key=lambda c: str(c.event_date))
    )
    return ", ".join(dict.fromkeys(labels))
