from datetime import date

import pytest

from lead_agent.config import Settings
from lead_agent.pipeline.verify import Rejected, find_quote, verify_evidence, verify_link
from lead_agent.schemas import ClaimKind, CrmAccount, CrmMatch, CustomerLink, Entity, Evidence, Page, Relation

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
        ({"event_date": date(2027, 1, 1)}, "after the run date"),
    ],
)
def test_rejects_bad_evidence(changes, problem):
    with pytest.raises(Rejected, match=problem):
        verify(**changes)


def test_rejects_a_page_about_another_company():
    with pytest.raises(Rejected, match="does not name the company"):
        verify_evidence(evidence(), "C1", ["Initech"], PAGES, SETTINGS)


GLOBEX = CrmAccount(
    account_name="Globex Inc",
    domain="globex.com",
    status="Customer",
    employees=10,
    last_activity_date=date(2026, 9, 1),
    notes="",
    quote="Globex Inc,globex.com,Customer,10,2026-09-01",
)
LINK = Entity(
    official_domain="acme.com",
    parent="Globex",
    customer_link=CustomerLink(
        customer="Globex Inc",
        url=URL,
        quote="Acme Ltd was formerly known as Old Acme and renamed in 2019 after Globex bought it.",
        event_date=date(2019, 5, 1),
    ),
)
PARENT = CrmMatch(account=GLOBEX, relation=Relation.PARENT)


def test_link_has_no_time_window_and_may_be_undated():
    claim = verify_link(LINK, "C1", ["Acme"], PARENT, PAGES)
    assert claim.kind == ClaimKind.LINK and claim.event_date == date(2019, 5, 1)
    undated = LINK.model_copy(
        update={"customer_link": LINK.customer_link.model_copy(update={"event_date": None})}
    )
    assert verify_link(undated, "C1", ["Acme"], PARENT, PAGES).event_date is None


def test_link_needs_evidence_and_a_page_naming_the_customer():
    with pytest.raises(Rejected, match="no link evidence"):
        verify_link(Entity(official_domain="acme.com", parent="Globex"), "C1", ["Acme"], PARENT, PAGES)
    other = GLOBEX.model_copy(update={"account_name": "Initech Ltd"})
    with pytest.raises(Rejected, match="does not name Initech"):
        verify_link(LINK, "C1", ["Acme"], CrmMatch(account=other, relation=Relation.PARENT), PAGES)
