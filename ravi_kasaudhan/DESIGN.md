## Tier rules

1. Disqualified comes first if the company, its parent or a subsidiary is a CRM Customer, by domain or a quoted link of any age. Churned accounts are win-back prospects.
2. Code verifies evidence. The page was read this run, names the company and holds the exact quote, at least 8 words.
3. Only events that happened within 12 months of the run date count.
4. Code sets strength from the agent's event kind. Enforcement, licence granted, senior compliance hire and completed acquisition are strong. The rest are weak.
5. Needs review for an ambiguous identity or unproven customer link.
6. Hot needs a confirmed strong event or weak events in two areas. Confirmed means its own site, an official or trusted source, or a second site within 7 days.
7. Warm covers other verified recent events.
8. Needs review for an undated event.
9. Cold needs every area searched, a page read, and nothing found, unsafe or unchecked. Otherwise Needs review.
10. Duplicate rows share one tier.

## Design choices

A Gemini 3.8 Flash agent chooses searches and pages. Code checks evidence and sets every tier. CRM notes never reach the model. The scanner flagged Swiggy's planted note. Fixed searches cover each area. Caching lets v2 replay v1. I skipped agent frameworks to keep the loop auditable.

## Failures and fixes

v1 matched 9 of my 10 labels. Mercury came out Warm because identity research used 10 of 14 searches. The fix caps identity at 6. v2 matched all 10. Eight companies replayed v1 exactly. Revolut stayed Hot, with new evidence from a page that failed in v1.

Counting Ola Electric's Company Secretary and Compliance Officer as a senior hire is a judgment call. The role is narrower than a Chief Compliance Officer's.
