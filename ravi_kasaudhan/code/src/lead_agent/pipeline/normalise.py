"""Name and domain normalisation, and grouping of rows that are the same company."""

import re

from lead_agent.schemas import Company, CrmAccount, Entity

# fmt: off
LEGAL_SUFFIXES = {
    "ag", "bv", "co", "company", "corp", "corporation", "gmbh", "inc", "incorporated",
    "limited", "llc", "ltd", "nv", "plc", "private", "pvt", "sa",
}
# fmt: on


def normalise_name(name: str) -> str:
    """'Synopsys, Inc.' -> 'synopsys'. Drops bracketed text and trailing legal suffixes."""
    without_brackets = re.sub(r"\(.*?\)", " ", name.lower())
    words = re.findall(r"[a-z0-9]+", without_brackets)
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def plain_words(text: str) -> str:
    """'Acme, Inc. (UK)' -> 'acme inc uk': lowercase words only, so names can be found in any text."""
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def name_aliases(name: str) -> set[str]:
    """'Paytm (One 97 Communications)' -> {'paytm', 'one 97 communications'}."""
    names = [name, *re.findall(r"\((.*?)\)", name)]
    return {normalise_name(n) for n in names} - {""}


def normalise_domain(domain: str) -> str:
    """'https://www.Example.com/about' -> 'example.com'."""
    domain = re.sub(r"^[a-z]+://", "", domain.strip().lower())
    domain = domain.split("/")[0]
    return domain.removeprefix("www.")


def entity_domain(entity: Entity | None) -> str | None:
    """The official domain the agent found, normalised, or None."""
    return normalise_domain(entity.official_domain) if entity and entity.official_domain else None


def find_crm_account(name: str, accounts: list[CrmAccount]) -> CrmAccount | None:
    """The CRM account with the same normalised name, if any. A hint, never proof."""
    aliases = name_aliases(name)
    for account in accounts:
        if aliases & name_aliases(account.account_name):
            return account
    return None


def group_companies(companies: list[Company], accounts: list[CrmAccount]) -> list[list[Company]]:
    """Pass 1 of dedupe: rows with the same normalised name, or the same CRM account, form one group."""
    groups: dict[str, list[Company]] = {}
    for company in companies:
        account = find_crm_account(company.name, accounts)
        key = account.account_name if account else normalise_name(company.name)
        groups.setdefault(key, []).append(company)
    return sorted(groups.values(), key=lambda group: group[0].company_id)
