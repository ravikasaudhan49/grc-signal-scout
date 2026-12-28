"""CRM matching in plain code. Notes are never read here: only names, domains and status."""

from lead_agent.pipeline.normalise import entity_domain, name_aliases, normalise_domain, plain_words
from lead_agent.schemas import Claim, ClaimKind, CrmAccount, CrmMatch, Entity, Relation


def match_crm(company_name: str, entity: Entity, accounts: list[CrmAccount]) -> list[CrmMatch]:
    """Every CRM account related to the company, and how it is related."""
    matches = []
    for account in accounts:
        relation = relation_to(account, company_name, entity)
        if relation:
            matches.append(CrmMatch(account=account, relation=relation))
    return matches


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


def is_same_account(name_or_domain: str, account: CrmAccount) -> bool:
    return bool(name_aliases(name_or_domain) & name_aliases(account.account_name)) or (
        normalise_domain(name_or_domain) == normalise_domain(account.domain)
    )


def crm_claim(company_id: str, account: CrmAccount) -> Claim:
    return Claim(
        company_id=company_id,
        kind=ClaimKind.CRM,
        claim=f"Our CRM lists {account.account_name} as a {account.status} account.",
        event_date=account.last_activity_date,
        url=f"crm:{account.account_name}",
        quote=account.quote,
    )
