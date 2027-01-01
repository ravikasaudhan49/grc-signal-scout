# Signal Scout

Upload a list of companies and your CRM. An AI agent researches each company on the live web and tells you
which ones to call first if you sell governance, risk and compliance software. You can watch it work, and
every result comes with its evidence: what happened, when, and the exact quote on the page it came from.

It runs on your own computer. There is no account and no database.

![Results: each company has a tier, the reason, and the evidence with exact quotes](docs/images/results.png)

## Start it

You need Python 3.12 or newer, a [Gemini](https://aistudio.google.com/apikey) key and a
[Tavily](https://app.tavily.com) key.

```bash
cp .env.example .env    # the first time: put your two keys in this file
make run                # opens http://127.0.0.1:8000
```

The keys are read from `.env` by the app on your computer. The page never sees them, and git ignores the file.

No keys yet? Start the app anyway and click **Open an example run**: the real results for the ten companies in
`examples/`, free to explore.

## Use it

**1. Add your files.** Drop in the two CSV files, or type company names. The page says what it found in them and
what the run would cost. Nothing is spent until you press **Start research**.

![The start page with both files added](docs/images/new-run.png)

**2. Watch it work.** Each company shows what the agent is doing right now. Click one to see every search and
page so far. A tier appears as soon as a company is done, and **Stop** ends the run but keeps what is finished.

![A run in progress](docs/images/live.png)

**3. Use the results.** Filter by tier and open a company to see why. Each source link opens the page at the
quote, in browsers that support it. **Download Excel** gives you the same results as a workbook, and past runs
stay in the sidebar.

## The two files

| File | Columns | |
|---|---|---|
| Companies | `company name`, `country` (optional) | or type the names on the page |
| CRM (optional) | `account name`, `status`, `domain` (optional but better) | status is Customer, Prospect or Churned |

Common header names from other tools (`Account Name`, `Website`, `Type`...) work too. Other columns, such as
notes, are ignored. Save an Excel workbook as CSV first. There are two example files in `examples/`.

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

With a paid Gemini key, a company costs about $0.09. Google also lists a
[free tier](https://ai.google.dev/gemini-api/docs/pricing) for this model: a key from a project without billing
is not charged, but it has lower limits and Google may use what you send to improve its products. The app always
shows the paid price. If a free key hits its limits, set `MAX_CONCURRENT_COMPANIES=1` in `.env`.

A company uses at most 10 Tavily searches (the free Tavily plan has 1,000 a month) and 10 pages. One run takes up to 50 companies and researches 8 at a time. Searches, pages and answers are kept for
7 days, so repeating a run is almost free. Every limit is in `backend/app/config.py`, and each can be set
in `.env` (for example `MAX_COMPANIES_PER_RUN=100`).

## What is saved

Each run is a folder in `runs/`: the companies and every step the agent took. Delete a folder to delete its
run. Your CRM file is never saved; a run only mentions the accounts that matched a company.
What leaves your computer: company names and what the agent reads go to Gemini, and search queries go to Tavily.
For your CRM, only the name and website of an account that matches a company or that a page mentions.

## The code

```
backend/             Python, FastAPI
  app/
    main.py          starts the app
    config.py        every setting and limit
    api/             the web routes, the runs, and the live activity text
    pipeline/        the steps in code: read files, match the CRM, check quotes, decide the tier
    agent/           the AI loop and its tools
    clients/         Gemini, Tavily and page download
    prompts/         what the AI is told
    report.py        the Excel file
  tests/
frontend/            the page: plain HTML, CSS and JavaScript, no build step
examples/            two example files, and hand labels to compare with
runs/, cache/        created when you use the app, never committed
```

The browser only talks to the backend, and the backend also serves the page, so there is one thing to start.

`make test` runs the tests, which need no keys and no network. After changing a prompt or a rule, run the
example files and compare with the hand labels: `make evaluate`. The examples were labelled for 10 December
2026, so start the app with `RUN_DATE=2026-12-10 make run` for that.
