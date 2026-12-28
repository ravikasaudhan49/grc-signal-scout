# Lead Research Agent

Researches each company in `data/companies.csv` on the live web and tiers it as a sales lead for NAVEX:
Hot, Warm, Cold, Disqualified or Needs review. Every tier cites at least one verified claim.

A Gemini agent decides how to research (which searches, which pages). Plain code decides what counts:
it checks every quote against the page it came from, applies the 12-month window, checks the CRM, and
sets the tier. The model never sets a tier. See `../DESIGN.md` for the rules.

## Setup

Requires Python 3.11+ and two API keys.

```bash
cp .env.example .env     # then fill in GEMINI_API_KEY and TAVILY_API_KEY
```

## Run (one command)

```bash
make run
```

This creates `.venv`, installs the package, researches all 10 companies and writes:

- `../results.xlsx`: the deliverable (Leads, Claims, Eval, Trace)
- `runs/v2/`: the same results.xlsx, `tiers.json`, and `log.jsonl` with every agent step

A full run takes about 5 minutes (5 companies in parallel) and costs about $1 on `gemini-3.8-flash`.
Results come from the live web, so a fresh run can differ from the submitted one.

## Other commands

```bash
make test                                    # offline tests, no API calls
make eval                                    # v1 and v2 against my hand labels
.venv/bin/lead-agent --run dev --companies C01,C08   # a subset, as a test run
.venv/bin/lead-agent --run dev --run-date 2026-12-10 # pin a different run date
make zip                                     # builds ../../ravi_kasaudhan.zip
```

- **Run date:** pinned to 2026-12-10 by default, so the 12-month window is the same on every run.
- **Run names:** output goes to `runs/<name>/`. An existing folder is never overwritten: a reused name
  gets a timestamp. Only a full run named `v2` writes `../results.xlsx`.
- **Cache:** searches, pages and model replies are cached in `cache/`, so rerunning the same thing costs
  nothing and gives the same answer. The cache is not part of the zip.
- **Settings:** any field in `src/lead_agent/config.py` can be set in `.env` (e.g. `MODEL=`,
  `MAX_CONCURRENT_COMPANIES=`).

## Layout

```
src/lead_agent/
  agent/        the agent loop and its five tools
  prompts/      every instruction to the model, as markdown files
  pipeline/     inputs, CRM matching, quote verification, tier rules, orchestration
  clients/      Gemini, Tavily, page fetcher (HTML and PDF)
  safety.py     scanner for injected instructions
  report.py     fills data/results_template.xlsx
  evaluate.py   compares runs with eval/my_labels.csv
eval/my_labels.csv   my hand labels, made before seeing any output; never read by the pipeline
runs/v1, runs/v2     the two reported runs
tests/               offline tests with a fake model
```
