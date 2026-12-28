"""Turns the agent's candidate evidence into claims, in plain code. Nothing the agent says is trusted:
the page must have been read in this run, the quote must be on it, and the page must name the company.
"""

from lead_agent.config import Settings
from lead_agent.pipeline.normalise import normalise_name, plain_words
from lead_agent.schemas import Claim, ClaimKind, CrmMatch, Entity, Evidence, Page

MIN_QUOTE_WORDS = 8

# Typographic characters a model tends to retype differently. One character each, so positions line up.
PLAIN_CHARACTERS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})


class Rejected(Exception):
    """A candidate that failed a check. The message says which one."""


class WrongCompany(Rejected):
    """The page is about some other company: the claim is not evidence about ours at all."""


def verify_evidence(
    evidence: Evidence, company_id: str, names: list[str], pages: dict[str, Page], settings: Settings
) -> Claim:
    """A SIGNAL, CONTEXT or UNDATED claim, depending only on the event date."""
    quote = checked_quote(evidence.url, evidence.quote, names, pages)
    date = evidence.event_date
    if date is None:
        kind = ClaimKind.UNDATED
    elif date > settings.run_date:
        raise Rejected(f"event date {date} is after the run date")
    elif date < settings.window_start:
        kind = ClaimKind.CONTEXT
    else:
        kind = ClaimKind.SIGNAL
    return Claim(
        company_id=company_id,
        kind=kind,
        claim=evidence.summary,
        event_date=date,
        url=evidence.url,
        quote=quote,
        event_kind=evidence.event_kind,
    )


def verify_link(
    entity: Entity, company_id: str, names: list[str], match: CrmMatch, pages: dict[str, Page]
) -> Claim:
    """A LINK claim to a customer account. The page must name both companies. Links have no time window,
    so a link is kept even when the page does not date it."""
    link = entity.customer_link
    if link is None:
        raise Rejected("no link evidence recorded")
    account = match.account
    quote = checked_quote(link.url, link.quote, names, pages)
    if not mentions(pages[link.url].text, account.account_name):
        raise Rejected(f"page does not name {account.account_name}")
    relation = match.relation.value.replace("_", " ")
    return Claim(
        company_id=company_id,
        kind=ClaimKind.LINK,
        claim=f"A public source links {names[0]} to our customer {account.account_name} ({relation}).",
        event_date=link.event_date,
        url=link.url,
        quote=quote,
    )


def checked_quote(url: str, quote: str, names: list[str], pages: dict[str, Page]) -> str:
    """The quote exactly as it appears on the page, after every check that does not involve dates."""
    found = quote_on_page(url, quote, pages)
    if not any(mentions(pages[url].text, name) for name in names):
        raise WrongCompany("page does not name the company")
    return found


def quote_on_page(url: str, quote: str, pages: dict[str, Page]) -> str:
    """The quote as written on a page read in this run. The agent's tools use this check too,
    so the agent hears about a bad quote while it can still fix it."""
    page = pages.get(url)
    if page is None:
        raise Rejected("page was not read in this run")
    if page.error:
        raise Rejected(f"page could not be read ({page.error})")
    found = find_quote(quote, page.text)
    if found is None:
        raise Rejected("quote is not on the page")
    if len(found.split()) < MIN_QUOTE_WORDS:
        raise Rejected(f"quote is shorter than {MIN_QUOTE_WORDS} words")
    return found


def find_quote(quote: str, text: str) -> str | None:
    """Finds the quote while ignoring whitespace and quote-style differences, and returns it as
    written on the page, so the stored quote can be found there with Ctrl+F."""
    page, positions = flatten(text)
    target, _ = flatten(quote.strip())
    start = page.find(target) if target else -1
    if start < 0:
        return None
    return text[positions[start] : positions[start + len(target) - 1] + 1]


def flatten(text: str) -> tuple[str, list[int]]:
    """Plain characters with whitespace runs collapsed, and the original position of each one kept."""
    chars: list[str] = []
    positions: list[int] = []
    for position, char in enumerate(text.translate(PLAIN_CHARACTERS)):
        if char.isspace():
            if not chars or chars[-1] == " ":
                continue
            char = " "
        chars.append(char)
        positions.append(position)
    return "".join(chars), positions


def mentions(text: str, name: str) -> bool:
    """Whether the text names the company, ignoring case, punctuation and legal suffixes."""
    words = normalise_name(name)
    return bool(words) and f" {words} " in f" {plain_words(text)} "
