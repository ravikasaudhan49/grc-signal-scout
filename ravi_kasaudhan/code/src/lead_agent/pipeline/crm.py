"""CRM matching in plain code. Notes are never read here: only names, domains and status."""

from lead_agent.pipeline.normalise import entity_domain, mentions, name_aliases, normalise_domain, plain_words
from lead_agent.schemas import Claim, ClaimKind, CrmAccount, CrmMatch, Entity, EventKind, Relation


def match_crm(company_name: str, entity: Entity, accounts: list[CrmAccount]) -> list[CrmMatch]:
    """Every CRM account related to the company, and how it is related."""
    return [
        CrmMatch(account=account, relation=relation)
        for account in accounts
        if (relation := relation_to(account, company_name, entity))
    ]


def relation_to(account: CrmAccount, company_name: str, entity: Entity) -> Relation | None:
    """Checked from strongest to weakest evidence; the first hit wins.

    A domain match is the company itself. A name match with a different (or unknown) domain
    could be another company with the same name, so it is only NAME_ONLY.
    """
    account_names = name_aliases(account.account_name)

    def named(*names: str | None) -> bool:
        return any(name_aliases(name) & account_names for name in names if name)

    if entity_domain(entity) == normalise_domain(account.domain):
        return Relation.SELF
    if named(company_name, *entity.legal_names):
        return Relation.NAME_ONLY
    if named(*entity.former_names):
        return Relation.FORMER_NAME
    if named(entity.parent):
        return Relation.PARENT
    if named(*entity.subsidiaries):
        return Relation.SUBSIDIARY
    if entity.customer_link and is_same_account(entity.customer_link.customer, account):
        return Relation.AGENT_CLAIM
    return None


def is_same_account(name_or_domain: str, account: CrmAccount) -> bool:
    return bool(name_aliases(name_or_domain) & name_aliases(account.account_name)) or (
        normalise_domain(name_or_domain) == normalise_domain(account.domain)
    )


def customers_named(text: str, customers: list[CrmAccount]) -> list[CrmAccount]:
    """The customers a text names, by account name or domain. Plain string matching, so checking
    thousands of accounts costs nothing and no customer list ever goes to the LLM."""
    plain = f" {plain_words(text)} "
    lower = text.lower()
    return [
        account
        for account in customers
        if any(f" {alias} " in plain for alias in name_aliases(account.account_name))
        or normalise_domain(account.domain) in lower
    ]


def acquired_customers(claims: list[Claim], customers: list[CrmAccount], name: str) -> list[CrmMatch]:
    """Customers linked to the company by a verified completed acquisition whose quote names them,
    whatever the agent recorded as its identity."""
    return [
        prove(CrmMatch(account=account, relation=Relation.ACQUISITION), claim, name)
        for claim in claims
        if claim.event_kind == EventKind.ACQUISITION_COMPLETED
        for account in customers_named(claim.quote, customers)
    ]


def prove_matches(matches: list[CrmMatch], link: Claim, page_text: str, name: str) -> list[CrmMatch]:
    """Adds the agent's verified link as proof to the accounts its page names. A same-name account with
    another domain cannot be proven this way: it may simply be a different company."""
    unprovable = (Relation.SELF, Relation.NAME_ONLY)
    return [
        prove(match, link, name)
        if match.relation not in unprovable and mentions(page_text, match.account.account_name)
        else match
        for match in matches
    ]


def prove(match: CrmMatch, evidence: Claim, name: str) -> CrmMatch:
    relation = match.relation.replace("_", " ")
    text = f"A public source links {name} to our customer {match.account.account_name} ({relation})."
    proof = evidence.model_copy(update={"kind": ClaimKind.LINK, "claim": text})
    return match.model_copy(update={"proof": proof})


def crm_claim(company_id: str, account: CrmAccount) -> Claim:
    return Claim(
        company_id=company_id,
        kind=ClaimKind.CRM,
        claim=f"Our CRM lists {account.account_name} as a {account.status} account.",
        event_date=account.last_activity_date,
        url=f"crm:{account.account_name}",
        quote=account.quote,
    )
