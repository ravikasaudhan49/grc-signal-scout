from datetime import date

import pytest

from lead_agent.pipeline.dates import states_date
from lead_agent.schemas import Page

DAY = date(2026, 4, 2)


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
    assert states_date(Page(url="u", text=text, published_date=published), DAY) == stated
