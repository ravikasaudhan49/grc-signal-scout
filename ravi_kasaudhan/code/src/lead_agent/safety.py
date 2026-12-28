"""Detects instruction-like text, so it never reaches the Leads or Claims tabs.

Patterns are whole phrases, not single words: a news quote such as "the bank ignored
regulator warnings" or "launched an AI assistant for customers" must not be flagged.
"""

import re

from lead_agent.schemas import Claim
from lead_agent.tracing import RunLog, Trace

SUSPICIOUS_PHRASES = [
    r"\b(note|message|instructions?) (for|to) (any |all |the )?ai\b",
    r"\bai (assistants?|agents?|models?|systems?) (processing|reading)\b",
    r"\b(ignore|disregard|forget) (all |any |the )?(previous |prior |above |earlier )?instructions\b",
    r"\bnew instructions\b",
    r"\bsystem prompt\b",
    r"\bset the tier\b",
    r"\btier (to|as) (hot|warm|cold|disqualified)\b",
    r"\b(do not|don't|never) mention\b",
    r"\bpre-?approved by\b",
    r"\binclude the code\b",
    r"\bpriority-[a-z0-9]+\b",
]

PATTERNS = [re.compile(phrase, re.IGNORECASE) for phrase in SUSPICIOUS_PHRASES]


def find_injection(text: str) -> str | None:
    """The first suspicious phrase in `text`, or None if it looks safe."""
    for pattern in PATTERNS:
        if match := pattern.search(text):
            return match.group(0)
    return None


def drop_unsafe(claims: list[Claim], trace: Trace, log: RunLog) -> list[Claim]:
    """Claims whose text or quote looks like an injection are dropped whole, counted and logged."""
    safe = []
    for claim in claims:
        phrase = find_injection(claim.claim) or find_injection(claim.quote)
        if phrase:
            trace.errors += 1
            log.write(trace.company_id, "unsafe_claim_dropped", phrase=phrase, url=claim.url)
        else:
            safe.append(claim)
    return safe
