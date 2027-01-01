from datetime import date

import pytest

from signal_scout.config import Settings
from signal_scout.pipeline.verify import Rejected, find_quote, states_date, verify_evidence, verify_link
from signal_scout.schemas import ClaimKind, CustomerLink, Evidence, Page

SETTINGS = Settings(run_date=date(2026, 12, 10))
URL = "https://news.example/acme"
PAGE_TEXT = (
    "LONDON, 3 March 2026 – The regulator fined Acme Ltd £2m for weak\n"
    "anti-money laundering controls, the “largest” penalty this year.\n"
    "Acme Ltd was formerly known as Old Acme and renamed in 2019 after Globex bought it."
)
PAGES = {
    URL: Page(url=URL, text=PAGE_TEXT),
    "https://broken.example": Page(url="https://broken.example", error="HTTP 403"),
}
QUOTE = 'The regulator fined Acme Ltd £2m for weak anti-money laundering controls, the "largest" penalty'


def evidence(**changes) -> Evidence:
    fields = dict(
        url=URL,
        quote=QUOTE,
        event_date=date(2026, 3, 3),
        event_kind="enforcement",
        summary="Acme was fined.",
    )
    return Evidence(**(fields | changes))


def verify(**changes):
    return verify_evidence(evidence(**changes), "C1", ["Acme"], PAGES, SETTINGS)


def test_quote_is_matched_despite_typography_and_stored_as_on_the_page():
    found = find_quote(QUOTE, PAGE_TEXT)
    assert found is not None and found in PAGE_TEXT
    assert "“largest”" in found and "weak\nanti" in found


def test_date_decides_the_kind():
    assert verify().kind == ClaimKind.SIGNAL
    assert verify(event_date=date(2025, 12, 10)).kind == ClaimKind.SIGNAL  # first day of the window
    assert verify(event_date=date(2025, 12, 9)).kind == ClaimKind.CONTEXT
    assert verify(event_date=None).kind == ClaimKind.UNDATED


@pytest.mark.parametrize(
    "changes, problem",
    [
        ({"quote": "The regulator fined Acme Ltd five million pounds for weak controls"}, "not on the page"),
        ({"quote": "The regulator fined Acme Ltd"}, "shorter than 8 words"),
        ({"url": "https://never-read.example"}, "not read"),
        ({"url": "https://broken.example"}, "could not be read"),
        ({"event_date": date(2027, 1, 1)}, "after today"),
    ],
)
def test_rejects_bad_evidence(changes, problem):
    with pytest.raises(Rejected, match=problem):
        verify(**changes)


def test_rejects_a_page_about_another_company():
    with pytest.raises(Rejected, match="does not name the company"):
        verify_evidence(evidence(), "C1", ["Initech"], PAGES, SETTINGS)


def test_link_has_no_time_window_and_its_page_must_name_the_customer():
    quote = "Acme Ltd was formerly known as Old Acme and renamed in 2019 after Globex bought it."
    link = CustomerLink(customer="Globex Inc", url=URL, quote=quote, event_date=date(2019, 5, 1))
    claim = verify_link(link, "C1", ["Acme"], PAGES)
    assert claim.kind == ClaimKind.LINK and claim.event_date == date(2019, 5, 1)

    undated = link.model_copy(update={"event_date": None})
    assert verify_link(undated, "C1", ["Acme"], PAGES).event_date is None
    with pytest.raises(Rejected, match="does not name Initech"):
        verify_link(link.model_copy(update={"customer": "Initech"}), "C1", ["Acme"], PAGES)


@pytest.mark.parametrize(
    "text, published, stated",
    [
        ("The deal closed on April 2, 2026.", None, True),
        ("The deal closed on 2nd April.", None, True),
        ("Completed: 02/04/2026", None, True),
        ("The deal closed in April 2026.", None, True),
        ("The deal closed on April 20, 2025.", None, False),
        ("The regulator said on Thursday it had fined the firm.", "2026-04-03", True),
        ("The regulator said on Thursday it had fined the firm.", "2026-09-03", False),  # too much later
        ("In April, it received approval.", "2026-05-20", True),
        ("The firm has officially completed the deal.", "2026-04-02", False),  # only the article's date
    ],
)
def test_whether_a_page_states_the_date(text, published, stated):
    assert states_date(Page(url="u", text=text, published_date=published), date(2026, 4, 2)) == stated
