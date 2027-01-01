"""Checks the agent's evidence in plain code. Nothing the agent says is trusted: the page must have been
read, the quote must be on it, and the page must name the company.

The agent's record tools run these checks, so the agent hears about a problem while it can still fix it.
"""

import re
from datetime import date

from signal_scout.config import Settings
from signal_scout.pipeline.normalise import mentions
from signal_scout.schemas import Claim, ClaimKind, CustomerLink, Evidence, Page

MIN_QUOTE_WORDS = 8

# Typographic characters a model tends to retype differently. One character each, so positions line up.
PLAIN_CHARACTERS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})

RELATIVE_WORDS = re.compile(
    r"\b(today|yesterday|(mon|tues|wednes|thurs|fri|satur|sun)day|(this|last|next) (week|month))\b",
    re.IGNORECASE,
)
RELATIVE_DAYS = 31  # how long after an event "last month" can still point to it
MONTH_DAYS = 330  # how long after an event "in April" can still point to it


class Rejected(Exception):
    """Evidence that failed a check. The message says which one; `fix` tells the agent what to do."""

    fix = "Read the page with read_page and copy the quote exactly from it"


class PageBlocked(Rejected):
    fix = "Find another page that reports the same thing and read it"


class WrongCompany(Rejected):
    """The page does not name the company it should be evidence about."""

    fix = "Use a page that names it"


class WrongDate(Rejected):
    fix = "Check when it happened, or leave the date empty"


def verify_evidence(
    evidence: Evidence, company_id: str, names: list[str], pages: dict[str, Page], settings: Settings
) -> Claim:
    """A SIGNAL, CONTEXT or UNDATED claim, depending only on the event date."""
    quote = verify_quote(evidence.url, evidence.quote, names, pages)
    return Claim(
        company_id=company_id,
        kind=kind_of(evidence, settings),
        claim=evidence.summary,
        event_date=evidence.event_date,
        url=evidence.url,
        quote=quote,
        event_kind=evidence.event_kind,
    )


def verify_link(link: CustomerLink, company_id: str, names: list[str], pages: dict[str, Page]) -> Claim:
    """A LINK claim: the page must name both the company and the customer. Links have no time window, so
    one is kept even when the page does not date it."""
    quote = verify_quote(link.url, link.quote, names, pages)
    if not mentions(pages[link.url].text, link.customer):
        raise WrongCompany(f"page does not name {link.customer}")
    return Claim(
        company_id=company_id,
        kind=ClaimKind.LINK,
        claim=f"The company is linked to our customer {link.customer}.",
        event_date=link.event_date,
        url=link.url,
        quote=quote,
    )


def kind_of(evidence: Evidence, settings: Settings) -> ClaimKind:
    day = evidence.event_date
    if day is None:
        return ClaimKind.UNDATED
    if day > settings.run_date:
        raise WrongDate(f"event date {day} is after today")
    return ClaimKind.CONTEXT if day < settings.window_start else ClaimKind.SIGNAL


def verify_quote(url: str, quote: str, names: list[str], pages: dict[str, Page]) -> str:
    """The quote exactly as written on its page, after every check that does not involve dates."""
    page = pages.get(url)
    if page is None:
        raise Rejected("page was not read in this run")
    if page.error:
        raise PageBlocked(f"page could not be read ({page.error})")
    found = find_quote(quote, page.text)
    if found is None:
        raise Rejected("quote is not on the page")
    if len(found.split()) < MIN_QUOTE_WORDS:
        raise Rejected(f"quote is shorter than {MIN_QUOTE_WORDS} words")
    if not any(mentions(page.text, name) for name in names):
        raise WrongCompany("page does not name the company")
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


def states_date(page: Page, day: date) -> bool:
    """Whether the page really says when it happened. Articles often retell old events as news, so a
    publication date alone is weak evidence. Better is a date in the text, or words such as "today" or
    "on Monday" in an article from that time."""
    if written_date(day).search(page.text):
        return True
    if page.published_date is None:
        return False
    days_later = (date.fromisoformat(page.published_date) - day).days
    if abs(days_later) <= RELATIVE_DAYS and RELATIVE_WORDS.search(page.text):
        return True
    in_month = rf"\b(in|early|late|mid-?)\s*{day:%B}\b"
    return 0 <= days_later <= MONTH_DAYS and bool(re.search(in_month, page.text, re.IGNORECASE))


def written_date(day: date) -> re.Pattern[str]:
    """The ways a page can write this date: in full, without the year, or as month and year."""
    full, short = day.strftime("%B"), day.strftime("%b")
    month = rf"({full}|{short}t?\.?)"  # "Sept" is as common as "Sep"
    number = rf"0?{day.day}(st|nd|rd|th)?"
    first, second, year = rf"0?{day.day}", rf"0?{day.month}", rf"({day.year}|{day:%y})"
    forms = [
        rf"{month}\s+{number}",
        rf"{number}(\s+of)?[\s-]+{month}",
        rf"{month},?\s+(of\s+)?{day.year}",
        day.isoformat(),
        rf"({first}[/.-]{second}|{second}[/.-]{first})[/.-]{year}",
    ]
    return re.compile(rf"\b({'|'.join(forms)})(?!\w)", re.IGNORECASE)
