"""Cuts a long page to the parts worth showing the agent.

Everything the agent reads is sent again with each later call, so a long page is paid for many times.
Quotes are still checked against the whole page, never against the excerpt.
"""

import re

OPENING_CHARS = 1_000  # always shown: the headline, the date and the first paragraphs
GAP = "\n[...]\n"

# A page is cut where a paragraph ends, or a sentence when the paragraph is very long, so a sentence is
# not shown in half. Text without sentences (tables, lists, some PDFs) is cut between words.
SENTENCE_END = r"[.!?][\"'”’)]*"
BLOCK = re.compile(
    rf".{{1,1200}}?{SENTENCE_END}(?=\s*\n|\s*$)"
    rf"|.{{200,800}}?{SENTENCE_END}(?=\s)"
    r"|.{1,800}(?=\s|$)"
    r"|.{1,800}",
    re.DOTALL,
)


def excerpt(text: str, size: int, cues: re.Pattern[str], anchors: list[re.Pattern[str]]) -> str:
    """The opening of the page and its most relevant blocks, in page order, up to `size` characters.

    A block scores one point per different cue word ("fined", "regulator") and two per anchor it
    mentions (the company's name, a year inside our window)."""
    if len(text) <= size:
        return text

    blocks = [match.span() for match in BLOCK.finditer(text)]
    opening = [block for block in blocks if block[0] < OPENING_CHARS]
    scores = {block: score(text[slice(*block)], cues, anchors) for block in blocks[len(opening) :]}

    chosen = set(opening)
    room = size - sum(end - start for start, end in opening)
    for block in sorted(scores, key=lambda block: (-scores[block], block)):
        length = block[1] - block[0]
        if scores[block] and length <= room:
            chosen.add(block)
            room -= length
    return join(text, sorted(chosen))


def score(block: str, cues: re.Pattern[str], anchors: list[re.Pattern[str]]) -> int:
    words = {match.group(0).lower() for match in cues.finditer(block)}
    return len(words) + 2 * sum(bool(anchor.search(block)) for anchor in anchors)


def join(text: str, blocks: list[tuple[int, int]]) -> str:
    """The blocks as on the page, with a marker wherever something was left out."""
    parts, previous_end = [], 0
    for start, end in blocks:
        if start != previous_end:
            parts.append(GAP)
        parts.append(text[start:end])
        previous_end = end
    if previous_end != len(text):
        parts.append(GAP)
    return "".join(parts)
