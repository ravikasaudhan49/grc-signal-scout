"""Name and domain normalisation, and grouping of rows that are the same company."""

import re

from lead_agent.schemas import Company, CrmAccount, Entity

# fmt: off
LEGAL_SUFFIXES = {
    "ag", "bv", "co", "company", "corp", "corporation", "gmbh", "inc", "incorporated",
    "limited", "llc", "ltd", "nv", "plc", "private", "pvt", "sa",
}
# fmt: on


def plain_words(text: str) -> str:
    """'Acme, Inc. (UK)' -> 'acme inc uk': lowercase words only, so names can be found in any text."""
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def normalise_name(name: str) -> str:
    """'Synopsys, Inc.' -> 'synopsys'. Drops bracketed text and trailing legal suffixes."""
    words = plain_words(re.sub(r"\(.*?\)", " ", name)).split()
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def name_aliases(name: str) -> set[str]:
    """'Paytm (One 97 Communications)' -> {'paytm', 'one 97 communications'}."""
    names = [name, *re.findall(r"\((.*?)\)", name)]
    return {normalise_name(n) for n in names} - {""}


def mentions(text: str, name: str) -> bool:
    """Whether the text names the company, ignoring case, punctuation and legal suffixes."""
    words = normalise_name(name)
    return bool(words) and f" {words} " in f" {plain_words(text)} "


def normalise_domain(domain: str) -> str:
    """'https://www.Example.com/about' -> 'example.com'."""
    domain = re.sub(r"^[a-z]+://", "", domain.strip().lower())
    return domain.split("/")[0].removeprefix("www.")


def entity_domain(entity: Entity | None) -> str | None:
    """The official domain the agent found, normalised, or None."""
    return normalise_domain(entity.official_domain) if entity and entity.official_domain else None


def company_names(companies: list[Company], entity: Entity | None) -> list[str]:
    """Every name a page may use for the company."""
    names = [company.name for company in companies]
    if entity:
        names += entity.legal_names + entity.former_names
    if domain := entity_domain(entity):  # razorpay.com -> "razorpay": pages often use the short brand
        names.append(domain.split(".")[0])
    return list(dict.fromkeys(names))


def find_crm_account(name: str, accounts: list[CrmAccount]) -> CrmAccount | None:
    """The CRM account with the same normalised name, if any. A hint, never proof."""
    aliases = name_aliases(name)
    return next((a for a in accounts if aliases & name_aliases(a.account_name)), None)


def group_companies(companies: list[Company], accounts: list[CrmAccount]) -> list[list[Company]]:
    """Rows with the same normalised name, or the same CRM account, form one group."""
    groups: dict[str, list[Company]] = {}
    for company in companies:
        account = find_crm_account(company.name, accounts)
        key = account.account_name if account else normalise_name(company.name)
        groups.setdefault(key, []).append(company)
    return sorted(groups.values(), key=lambda group: group[0].company_id)
