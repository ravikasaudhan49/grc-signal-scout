import re

from signal_scout.agent.excerpt import GAP, excerpt

CUES = re.compile(r"\b(fined|regulator)\b", re.IGNORECASE)
ACME = re.compile(r"\bacme\b", re.IGNORECASE)
FILLER = "The weather was mild and the market was quiet for most of the day.\n" * 40
EVENT = "The regulator fined Acme for weak controls in March 2026.\n"


def test_a_short_page_is_shown_whole():
    assert excerpt(EVENT, 5_000, CUES, [ACME]) == EVENT


def test_a_long_page_keeps_its_opening_and_the_relevant_paragraph():
    page = "Headline of the page.\n" + FILLER + EVENT + FILLER
    shown = excerpt(page, 1_500, CUES, [ACME])

    assert shown.startswith("Headline of the page.")
    assert EVENT.strip() in shown
    assert GAP in shown and len(shown) < 1_600


def test_every_part_shown_is_exactly_as_on_the_page():
    page = FILLER + EVENT + "x" * 3_000 + FILLER + EVENT
    for part in excerpt(page, 2_000, CUES, [ACME]).split(GAP):
        assert part in page
