# CLAUDE.md: Signal Scout

A local web app for one user (me). It researches companies on the live web and tiers them as sales leads for
compliance software. README.md says what it does and how to run it; this file holds the decisions.

It grew out of a take-home. That version is finished: never change `main`, the tag `submitted-2026-12-11`
or the branch `optimization`. Nothing here has to follow the take-home's rules.

## Layout

`backend/` (Python package `app`, its tests and its own `.venv`) and `frontend/` (static files the backend
serves) are separate folders; README.md lists what is inside. `.env`, `runs/` and `cache/` sit in the project
folder. Paths start from `ROOT` in `backend/app/config.py`.

## Decisions

- **Local only.** The server listens on 127.0.0.1 and refuses other host names. No login, no database.
- **Keys live in `.env` only.** The page never asks for, receives or shows a key. The repo is public: before a
  commit or push, search the changes for the real key values.
- **`runs/` and `cache/` are never committed**, and the uploaded CRM is never written to disk.
- **Plain HTML, CSS and JavaScript**, no build step. Page text is added as text, never as HTML.
- **One event log per run.** `events.jsonl` is the live feed and the history; `backend/app/api/activity.py` turns its
  events into plain words. A new kind of step needs a log line and one `case` there.
- **The AI researches, code decides.** The AI never sets a tier. A claim counts only if its exact quote is on a
  page that was read. A wrong Hot is the worst mistake, so doubt becomes Needs review.
- **CRM data and the AI.** Notes are not even read. The AI sees an account's name and website only when it
  matches the company or a page names it. The customer list is never sent.
- **Nothing about a specific company in code or prompts.** `examples/labels.csv` is only for comparing.
- **Two separate conversations per company** (identity, then signals), each append-only so Gemini's cache
  discount applies. Limits per company: 10 searches, 10 pages.

## Tier rules (`backend/app/pipeline/tiering.py`, first match wins)

1. Disqualified: a CRM customer, or linked to one by a verified quote of any age.
2. Needs review: identity missing or ambiguous, or a possible customer link that could not be verified.
3. Hot: one confirmed strong event, or weak events in two areas. Confirmed means the company's own site, a
   government site, a trusted source, or two sites reporting it within 7 days.
4. Warm: one weak event, or an unconfirmed strong one.
5. Needs review: an event without a date, or research that could not be completed.
6. Cold: every area searched, pages read, nothing recent found.

An event counts only if it happened in the 12 months before the run. Churned customers are not disqualified.

## Working on it

- Keep it small and readable. Say why when a decision is not obvious, and tell me when I am wrong.
- `make test` before every commit. Live runs cost about $0.09 per company: ask before running more than one.
- Results vary between live runs: judge a prompt change on several, and never tune to one label.
- Update README.md and this file together with the code.
