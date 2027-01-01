# Signal Scout

Upload a list of companies and your CRM. An AI agent researches each company on the live web and tells you
which ones to call first if you sell governance, risk and compliance software. You can watch it work, and
every result comes with its evidence: what happened, when, and the exact quote on the page it came from.

It runs on your own computer. There is no account, no database and no cloud part.

## Start it

You need Python 3.12 or newer, a [Gemini](https://aistudio.google.com/apikey) key and a
[Tavily](https://app.tavily.com) key.

```bash
cp .env.example .env    # the first time: put your two keys in this file
make run                # opens http://127.0.0.1:8000
```

The keys are read from `.env` by the app on your computer. The page never sees them, and git ignores the file.

## The two files

| File | Columns | |
|---|---|---|
| Companies | `company name`, `country` (optional) | or type the names on the page |
| CRM (optional) | `account name`, `status`, `domain` (optional but better) | status is Customer, Prospect or Churned |

Common header names from other tools (`Account Name`, `Website`, `Type`...) work too. Other columns, such as
notes, are ignored. There are two example files in `examples/`.

## What the tiers mean

| Tier | Meaning |
|---|---|
| **Hot** | A confirmed strong event in the last 12 months, or weak events in two different areas |
| **Warm** | One weak event, or a strong one that only a less-known source reports |
| **Cold** | Every area was searched and nothing recent was found |
| **Needs review** | Something is unclear, and the reason says what |
| **Disqualified** | Already your customer, or its parent, subsidiary or former name is |

Strong events: fines and enforcement, a licence granted, a new head of compliance or risk, a completed
acquisition. Weak events: an investigation, other compliance hiring, an announced deal, a sale of a business.

The AI only researches. Plain code checks every quote against its page and sets the tier, so a misread page or
a page that tries to give the AI instructions cannot make a company Hot.

## Cost and limits

About $0.09 of Gemini use per company, shown before you start, and at most 10 Tavily searches and 10 pages per
company. One run takes up to 50 companies and researches 8 at a time. Searches, pages and answers are kept for
7 days, so repeating a run is almost free. Every limit is in `src/signal_scout/config.py`, and each can be set
in `.env` (for example `MAX_COMPANIES_PER_RUN=100`).

## What is saved

Each run is a folder in `runs/`: the companies and every step the agent took. Delete a folder to delete its
run. Your CRM file is never saved; a run only mentions the accounts that matched a company.
What leaves your computer: company names and what the agent reads go to Gemini, and search queries go to Tavily.
For your CRM, only the name and website of an account that matches a company or that a page mentions.

## The code

```
src/signal_scout/
  web/         the server, the runs, the live activity text, and the page in static/
  pipeline/    the steps in code: read files, match the CRM, check quotes, decide the tier
  agent/       the AI loop and its tools
  clients/     Gemini, Tavily and page download
  prompts/     what the AI is told
  report.py    the Excel file
```

`make test` runs the tests, which need no keys and no network. After changing a prompt or a rule, run the
example files and compare with the hand labels: `.venv/bin/python -m signal_scout.evaluate`. The examples were
labelled for 10 December 2026, so start the app with `RUN_DATE=2026-12-10 make run` for that.
