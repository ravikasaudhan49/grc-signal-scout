"""Checks whether a page really says when an event happened.

Articles often retell old events as news, so a publication date is weak evidence of an event date. Better
evidence is a date in the text, or words such as "today" or "on Monday" in an article from that time.
"""

import re
from datetime import date

from lead_agent.schemas import Page

RELATIVE_WORDS = re.compile(
    r"\b(today|yesterday|(mon|tues|wednes|thurs|fri|satur|sun)day|(this|last|next) (week|month))\b",
    re.IGNORECASE,
)
RELATIVE_DAYS = 31  # how long after an event "last month" can still point to it
MONTH_DAYS = 330  # how long after an event "in April" can still point to it


def states_date(page: Page, day: date) -> bool:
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
