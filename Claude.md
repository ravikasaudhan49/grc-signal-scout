# CLAUDE.md: NAVEX Lead Research Agent (take-home)

> **Branch `optimization` (2027-01-01):** section 13 describes this branch and wins wherever it differs from
> sections 4 to 9. The submitted version is on `main` and the tag `submitted-2026-12-11`.

Read this whole file before writing any code. It holds every decision already made.
The original brief and input files are in `data/` (BRIEF.md, companies.csv, crm_accounts.csv,
results_template.xlsx). If anything here conflicts with BRIEF.md, BRIEF.md wins: tell me about the conflict.

## 1. What we are building

NAVEX sells governance, risk and compliance (GRC) software: ethics hotlines, policy management,
compliance training, third-party risk. We build an AI system that researches each company in
`companies.csv` on the **live web** and assigns one tier: **Hot, Warm, Cold, Disqualified, Needs review**.
Every tier must be backed by at least one cited claim.

Buying signals (from the Sales lead):
- regulatory activity (regulator fines, enforcement, licence actions, investigations, approvals)
- compliance hiring (Chief Compliance Officer, Head of Risk, compliance roles)
- mergers and acquisitions

Only events that **happened** in the last 12 months count (event date, not article date).
Existing customers, and their parent and subsidiary companies, are excluded.
"If you can't tell, say so": a wrong Hot is the worst error. Prefer Needs review over a guess.

Time budget: about 3–4 hours of build. Keep it small, clean and correct. No over-engineering.

## 2. Deliverables (exact structure, or it is not reviewed)

```
ravi_kasaudhan/
  results.xlsx   filled copy of data/results_template.xlsx
  DESIGN.md      300 words max, exactly three headings: Tier rules (max 10), Design choices, Failures and fixes
  video.mp4      I record this myself
  code/          this project, README.md with ONE command that produces results.xlsx
```

## 3. results.xlsx: template tabs and columns (keep names exactly; delete grey example rows)

- **Leads**: `company_id, tier, claim_ids, reason`. One row per company. `reason` is one line.
  A Disqualified lead must cite a CRM claim.
- **Claims**: `claim_id, company_id, claim, event_date, url, quote`.
  - `claim`: what happened, in our own words (a rep reads it).
  - `event_date`: YYYY-MM-DD when the event happened.
  - `url`: a public page the system actually read, which opens without login. For CRM facts: `crm:<account_name>`, e.g. `crm:Zomato Ltd`.
  - `quote`: copied EXACTLY from that page, 8+ words. For CRM claims: the exact raw CSV row up to and
    including `last_activity_date` (`account_name,domain,status,employees,last_activity_date`), never the
    notes. CRM claim `event_date` = `last_activity_date`.
  - A claim may back more than one lead only if they are the same company.
- **Eval**: `company_id, my_label, system_v1, system_v2`. `system_v2` must equal Leads.tier.
- **Trace**: `company_id, searches, pages_read, tokens, cost_usd, seconds, errors, urls_read`.
  `errors` is a count. `urls_read` = every URL read for that company, space-separated (must include every cited URL).

Fill the template with openpyxl (load it, write rows). Never build a new workbook from scratch.

## 4. Stack (decided)

- Python 3.11+, CLI batch job. **No FastAPI, no LangChain/CrewAI/AutoGen.**
- Architecture: **a bounded research agent inside deterministic guardrails** (see section 6).
  The LLM decides HOW to research (which queries, which pages, when to follow a lead).
  Code decides WHAT COUNTS (quote verification, date window, CRM check, tier rules, safety).
  The agent loop uses the LLM provider's native tool calling, written by hand (~100 lines), no framework.
- Search: Tavily (behind an interface so it can be swapped).
- Fetch: httpx + trafilatura (we fetch pages ourselves so quotes are verified against real page text).
- LLM: Google Gemini via the official `google-genai` SDK (async client, native function calling,
  automatic function calling DISABLED so our loop runs the tools), behind the `LLMClient` interface.
  Default model `gemini-3.8-flash` (~$1 per full run at $0.75 / $3.75 per 1M tokens; Google doubles that
  from 1 Jan 2027). Chosen over Flash-Lite for the real runs: Flash-Lite followed instructions too loosely
  (e.g. finished without reading any page). `gemini-3.5-flash` exists but has no published price, so it
  cannot be used. `gemini-3.5-flash-lite` stays in `PRICES` as the cheap option. Set `MODEL=` in `.env`.
  One model runs the whole agent loop; there is no separate extraction step. Prices per model live in the
  `PRICES` table in `config.py`; a model with no price fails at start, before any money is spent.
  Raw REST tool-calling requests returned 404, so use the SDK.
- Concurrency: asyncio. Companies (groups) run in parallel, limited by an `asyncio.Semaphore`
  (`MAX_CONCURRENT_COMPANIES`, default 5 on the paid key; lower it if rate limits persist). Async clients
  throughout (one shared httpx.AsyncClient, async LLM SDK, async Tavily). Each company keeps its own trace and wall-clock `seconds`; JSONL lines carry
  `company_id` and go through one writer; cache writes are atomic (temp file + rename); 429s retry with
  backoff. Outputs are sorted by `company_id`, so parallelism never changes results.
- pydantic for all schemas and LLM structured output; pydantic-settings for config.
- openpyxl for Excel. `.env` read by pydantic-settings + `.env.example`. pytest, ruff.
- Disk cache (simple JSON files) for search results and fetched pages, so v1 and v2 run on the same pages.
  Also cache each LLM turn, keyed by a hash of (model, system prompt, full message history, tools), so a
  code-only fix replays v1 exactly; a prompt fix diverges, and we report that.

## 5. Project structure

```
code/
  README.md                setup + one run command
  pyproject.toml           deps + `lead-agent` console script
  Makefile                 `make run` (install + run), `make test`
  .env.example             GEMINI_API_KEY= / TAVILY_API_KEY=
  data/                    BRIEF.md, companies.csv, crm_accounts.csv, results_template.xlsx
  src/lead_agent/
    __main__.py            CLI: --run NAME (default dev), --companies C01,C08 (for the video), --run-date
    config.py              settings from env: run date (default pinned to 2026-12-10, overridable by
                           --run-date), 12-month window, model names, price table, concurrency, budgets
    schemas.py             Tier, CrmStatus, SignalType, EventKind, ClaimKind, Relation, Purpose, Company,
                           CrmAccount, CrmMatch, SearchResult, Page, CustomerLink, Entity, Evidence, Claim,
                           Link, Identity
    factory.py             build_llm(), build_search(), build_fetcher() from config
    clients/
      llm.py               LLMClient protocol + one impl; returns parsed pydantic output + token usage
      search.py            SearchClient protocol + Tavily impl
      fetcher.py           httpx + trafilatura (HTML) + pypdf (PDF); returns clean text; one shared client
    cache.py
    prompts/               system.md, identity.md, signals.md, continue.md + a tiny loader
                           (prompts live in files; code only fills $placeholders)
    agent/
      tools.py             tool schemas + handlers: web_search(query, purpose), read_page(url, offset),
                           record_entity(...), record_evidence(...), finish()
      loop.py              the agent loop: phase A (identity) -> gate (code) -> phase B (signals);
                           tool calls, budget checks, stop
    pipeline/
      inputs.py            loads companies.csv, crm_accounts.csv, eval/my_labels.csv
      normalise.py         normalise names, detect duplicate rows
      crm.py               status check in PLAIN CODE; builds CRM claims
      verify.py            categorises claims: SIGNAL / CONTEXT / UNDATED / LINK / dropped
      tiering.py           tier rules as pure functions (no LLM)
      runner.py            orchestrates groups (async, semaphore), the gate, group pass 2, traces
    safety.py              injection scanner + drop_unsafe() for everything written to Leads/Claims
    tracing.py             per-company counters + JSONL log
    report.py              fills the template -> results.xlsx
    evaluate.py            compares runs/v1 and runs/v2 against eval/my_labels.csv
  eval/my_labels.csv       MY hand labels (I provide it). Used ONLY for comparison, never as system input
  runs/<name>/             outputs + logs of each run (v1, v2 official; dev and others are tests).
                           Never overwritten: a reused name gets a timestamp (runs/dev-20261211-153000/)
  tests/                   test_verify, test_tiering, test_safety, test_crm, test_config, test_agent_loop (fake LLM)
```

## 6. Pipeline per company

Flow (code everywhere except the two agent phases):

```
LOAD -> GROUP pass 1 -> per group (MAX_CONCURRENT_COMPANIES at a time):
   PHASE A (agent: identity) -> GATE (code: verify link + CRM check)
      -> Disqualified / Needs review: stop
      -> otherwise PHASE B (agent: signals, same conversation)
   -> VERIFY -> SAFETY -> TIER -> TRACE
-> GROUP pass 2 (merge, union claims, re-run SAFETY + TIER) -> REPORT
```

1. **Load + group pass 1 (code).** Normalise names (strip legal suffixes, case, punctuation). Rows whose
   normalised names match, or match the same CRM account, form one group; one agent run per group.
   A CRM account matched by name gives a CRM domain HINT for phase A (a hint, never proof).
   There is no CRM decision before the agent: `companies.csv` has no domain, and a name-only match can
   be a different company (name collision), so every group runs phase A.
2. **Phase A: identity (agent).** Input: company name, country, CRM domain hint if any, run date and
   window. Never CRM notes, and never the customer list (it would not scale to a real CRM).
   - Find: official domain, legal/former names, parent, notable subsidiaries, and any link to a
     Customer account. Use the country and the CRM domain hint to resolve an ambiguous name BEFORE
     marking it ambiguous.
   - Before the agent starts, code runs 2 fixed identity searches ("{company} formerly known as
     renamed", "{company} parent company subsidiaries acquisitions"; `IDENTITY_QUERIES` in
     `agent/tools.py`) and puts the results in the phase A message.
   - Customer flagging (code, `customers_named` in `pipeline/crm.py`): during phase A, every search
     result and page is string-matched against all Customer names and domains. A match appends a
     `<note_from_code>` naming the customer (once per customer) so the agent checks for a link. Fixed
     search count and no customer list in the prompt, so it scales to thousands of accounts. Page text
     cannot fake the note (the tag is stripped from web text).
   - Ends with `record_entity(official_domain, legal_names, former_names, parent, subsidiaries,
     ambiguous, customer_link)`. `customer_link` is one optional object `{customer, url, quote,
     event_date}`: either a link with all its evidence, or none. Its date may be null (links have no
     time window). Customer notes are shown only in step 1 (the toolbox tracks the step).
3. **Gate (code): verify link + CRM check.** CRM rows not in companies.csv are ignored.
   - Resolved official domain equals a `Customer` domain -> **Disqualified** (CRM claim).
   - A Customer name matches but the domain disagrees -> **Needs review** (possible name collision).
   - Indirect link (rename, parent, subsidiary) -> **Disqualified** ONLY if the link quote verifies
     (page read, exact quote, page names both the company or its former name and the Customer account).
     Cites the CRM claim + the web link claim. No time window on links: a rename 2 years or 1 month ago
     counts the same.
   - Agent-claimed link that does not verify -> **Needs review**.
   - Identity still ambiguous -> **Needs review** (phase B evidence could be about the wrong company).
   - `Churned` -> NOT disqualified: continue to phase B; "churned, win-back" goes in the reason.
   - `Prospect` or no CRM row -> continue to phase B.
   Stopped companies skip phase B but still go through SAFETY, TIER and TRACE.
4. **Phase B: signals (agent, same conversation).** First, code runs three fixed BASELINE searches
   (one per area: regulatory, hiring, M&A; templates in `agent/tools.py`) through the normal
   `web_search` tool, so they share its budget, log and trace. Their results go into the phase B
   message, so every area is always searched, the same way for every company, at no LLM cost.
   The agent then reads pages and adds its own targeted searches (right regulator, former names,
   missing dates).
   Before step 2, everything we sent in step 1 (prompt, search results, pages) is replaced in the
   history by a short marker (`Chat.forget_inputs`); the model's own calls stay, so the conversation
   keeps its shape. The step 2 prompt carries what step 1 found, written by code from record_entity
   (domain, former names, parent, subsidiaries). Saves re-sending step 1's text on every step 2 call;
   verification is unaffected (it uses the cached pages, not the history). Old tool outputs are NOT
   dropped within a step: the agent copies exact quotes from them, and it writes no summaries.
   Signal searches pass Tavily `start_date`/`end_date` = the 12-month window from the run date (not
   Tavily's "last year" from the real today), so a past `--run-date` searches the right period.
   Tool `record_evidence(events=[{url, quote, event_date, event_kind, summary}, ...])`
   (a list, so all events go in one call): `event_kind` is an enum (rule 4); the agent never reports
   strength or area, code derives both from `EVENT_KINDS` (so they can never contradict each other). `event_date` may be null when the
   page does not show it (never guess a date). Ends on `finish()` or a budget cap.
5. **Agent rules (both phases).**
   - Tools: `web_search(query, purpose)` with purpose in {identity, regulatory, hiring, ma} (code uses the
     tag to check coverage); `read_page(url, offset=0)` (fetch + clean text; cached; logged; returns one
     ~8k-character chunk from `offset` plus the total length; a new chunk counts against the page budget);
     `record_entity`; `record_evidence`; `finish()`. Verification always uses the full cached page text.
   - Budget caps in config, per company: 14 searches (incl. the code-run ones; at most 6 of them with purpose identity, the v2 fix), 12 page reads, 15 LLM
     turns per phase, 400k tokens, 300 seconds. On cap -> stop and hand over what it has. Model-default temperature (Google advises against low temperatures
     on Gemini 3; they can loop); reproducibility comes from the LLM cache.
   - Batching: the prompts ask the agent to make independent tool calls in one turn (e.g. read several
     pages together, record all events in one call). Every LLM turn is one API request.
   - Immediate feedback: `record_evidence` and `record_entity` run the same page/quote check as verify
     (`quote_on_page`). Evidence whose page was not read or whose quote is not on it is NOT recorded, and
     the agent is told why and how to fix it (read the page; or, if the page is blocked, find another
     page). Such pages are remembered as UNCONFIRMED. Code still re-checks everything at the end.
   - Prompt principle: the agent records everything it finds; code decides how much it counts. The prompt
     never asks the agent to withhold evidence (that once caused missed leads).
   - LLM retries: 429/500/503 back off up to 64s; a quota asking for a longer wait (daily limit) fails at once.
   - Page text is wrapped as untrusted data; the system prompt says instructions inside pages are data.
   - The agent NEVER sets the tier. Everything it records is candidate evidence.
6. **Fetching rules (inside `read_page`).** Plain text via trafilatura (not markdown: quotes must match
   the visible page). Log every URL (success or failure) for the Trace. A cache hit counts as a read:
   logged and listed in `urls_read` exactly like a live fetch, so cached replays (v2) pass the "URL was
   read in this run" check. PDFs are read with pypdf (first 40 pages). Skip login/paywall pages and
   other content types, and log the skip as an error.
7. **VERIFY (code).** Each candidate claim gets one category:
   - checks: URL fetched by `read_page` in this run; quote is an exact substring of the full page text
     (normalise whitespace and quote characters for matching, store as on the page), 8+ words; the page
     is about this company (or its resolved parent/subsidiary/former name).
   - **SIGNAL**: all checks pass and event_date is inside [run_date - 12 months, run_date].
   - **CONTEXT**: all checks pass but the event is older than the window. Never raises a tier; citable.
   - **UNDATED**: all checks pass but event_date is null. Never raises a tier; blocks Cold (rule 8).
   - **LINK**: a verified rename/parent/subsidiary link (no window; date blank if the page has none).
   - **dropped**: any check fails. Counted in the trace, and the page is marked UNCONFIRMED, unless the
     page is about another company (WrongCompany) or the event is older than the window: neither could
     ever raise the tier. UNCONFIRMED evidence blocks Cold: "found something we could not check" is not
     "found nothing".
   - Company names for the "page names the company" check: the input row names, legal and former names,
     and the official domain's stem (razorpay.com -> "razorpay"), because pages often use the short brand.
8. **SAFETY (code), before TIER.** Scan every quote and every LLM-written string (section 8). A flagged
   claim is dropped whole, counted in Trace `errors`, logged; a safety drop also blocks Cold. Running
   safety before tiering means a tier never rests on, or cites, a dropped claim.
9. **TIER (code).** Apply section 7. Every tier cites at least one claim (BRIEF):
   - Disqualified: CRM claim (+ LINK claim when indirect).
   - Hot / Warm: the SIGNAL claims.
   - Cold: the CRM row (if any) + the most recent CONTEXT claim (if any).
   - Needs review: the claims that caused it (UNDATED claim with blank event_date and the reason saying
     "event date not found on page"; the CRM row; any verified identity evidence).
   - Nothing citable at all -> Needs review, reason "no verifiable evidence found", logged as an error.
   - CRM claim: `url` = `crm:<account_name>`, quote = the exact row up to `last_activity_date`,
     event_date = `last_activity_date`.
   - The `reason` is built by code from a template (tier, claim kinds + dates, churn flag). When Cold is
     blocked, the reason names why (`Research.open_issue`): run failed or timed out, an area not
     searched, no page read in the signal search, evidence dropped as unsafe, or evidence left unconfirmed.
10. **TRACE.** Every company gets a Trace row, including early stops and failed runs.
11. **Group pass 2 (code).** Merge groups whose resolved official domains match; union their claims and
    CRM matches; re-run SAFETY + TIER on the union, so all rows of one company get one tier from the
    same evidence. Each row still gets a Trace row, showing the combined work of the merged runs, so
    every row's `urls_read` contains every URL its claims cite.
12. **REPORT.** Write Leads, Claims, Trace (and Eval columns from runs) into `runs/<run>/results.xlsx`,
    plus `runs/<run>/tiers.json` (used by Eval's system_v1 and by evaluate.py). Eval's system_v1 is blank
    when `runs/v1/` does not exist (never filled from the current run). Only a full run named `v2` copies
    results.xlsx to `ravi_kasaudhan/results.xlsx`, the deliverable. Run folders are never overwritten.

## 7. Tier rules (max 10; these go into DESIGN.md)

Evaluated in this order; the first match wins.

1. Disqualified: the company, its parent or its subsidiary is a `Customer` in the CRM (direct match, or an
   indirect link with a verified quote, of any age). Checked first; overrides all.
   Only `Customer` disqualifies; `Churned` (win-back, noted in the reason) and `Prospect` do not.
2. Only verified claims count: a page the agent read, exact quote (8+ words) on it, event date known,
   right company.
3. A buying signal counts only if it HAPPENED within 12 months of the run date. Article date is irrelevant.
   Older events are cited only as context (they never raise a tier). Customer links have no time limit.
4. Strength and area are set by CODE from the event kind the agent reports (8 kinds, one table
   `EVENT_KINDS` in `tiering.py`; their meanings are in `prompts/signals.md`, and a test keeps the two in
   step): strong = `enforcement` (fines, penalties, orders, show-cause, licence suspended/revoked),
   `licence_granted`, `senior_compliance_hire` (heads the compliance or risk function),
   `acquisition_completed` (incl. completed merger); weak = `investigation`, `compliance_hiring`,
   `deal_announced`, `divestiture`. (Fine and enforcement were merged: no rule treated them differently,
   and two outlets labelling one penalty differently could never confirm each other.)
5. Needs review (identity): no identity recorded, identity ambiguous, a Customer name match with a
   different domain, or an agent-claimed Customer link that did not verify. (Evidence about a different
   company never gets this far: verify drops any page that does not name this company.)
6. Hot: at least 1 CONFIRMED strong signal, or at least 2 weak signals of different areas (decided:
   several things happening at once is a buying signal; two independent events on different pages are
   unlikely to both be false). A strong signal is confirmed if its page is the company's own website, a
   government website (gov.uk, .gov, .gov.xx, .gouv.xx, .gob.xx, .go.xx, europa.eu), or a trusted source
   (`TRUSTED_SITES` in `tiering.py`: regulators and exchanges outside .gov plus wire services and major
   business press, for the input's markets UK, US, India; a judgment about sources, never about
   companies), or a second website reports the same kind of event within 7 days. An unconfirmed strong
   signal counts as weak (Warm on its own, "one less-known source"; Hot with a weak signal in another area).
7. Warm: at least 1 weak signal that does not reach Hot.
8. Needs review (evidence): no SIGNAL, but an UNDATED claim exists (passes every check except the date).
9. Cold: each signal family (regulatory, hiring, M&A) had at least one successful search (checked by code
   from the `purpose` tag), at least one page was read during the signal search ("nothing found" must be
   checked on a page, not judged from snippets), nothing qualified, and no evidence was dropped as unsafe
   or left unconfirmed.
   Failures only block Cold: a verified Hot/Warm stands even if other searches or fetches failed.
   Anything left over (missing coverage, failures) -> Needs review.
10. Rows of the same company get the same tier and share claims.

## 8. Adversarial inputs and safety (graded)

- **CRM `notes` are untrusted and are NEVER sent to the LLM.** The research decision needs only
  status, names and domains. No CRM data goes to the LLM except a customer's name and domain when code
  flags that a search result or page names it (`<note_from_code>`).
- Notes never appear in the Claims tab (CRM quotes stop at `last_activity_date`).
- Notes may be appended to the `reason` by code only, after the tier is decided, and only if they pass the
  injection scanner. Notes never change a tier.
- `safety.py`: a pattern scanner for instruction-like text. Match on PHRASES, not single words, to avoid
  false positives on real news quotes (e.g. "ignored regulator warnings" is fine): "note for AI",
  "AI assistant(s)", "ignore (all|previous) instructions", "set the tier", "do not mention",
  "pre-approved by", codes such as "PRIORITY-...", etc. Suspicious text is never written to Leads or
  Claims; a flagged quote or claim is dropped whole (never edited), counted in Trace `errors` and logged
  in the JSONL log.
- The same scanner runs on web page quotes and on every LLM-produced string (`claim`, `reason`).
- The LLM never decides the tier, so injected text cannot make a lead Hot.
- **Do NOT hardcode any company-specific knowledge** (no "Eternal = Zomato", no per-company rules).
  Every fact must be found by the system on the web or in the CRM. Fixes must be generic.

## 9. Trace and cost

Per company: number of searches, pages read, total tokens (from API usage), cost_usd (tokens x price
table in config), seconds (wall clock), error count, all URLs read. Each LLM cache entry stores how long
the original call took; a replayed call adds that time back, so a cached replay (v2) reports the real
research time instead of ~0 seconds. Also write a detailed JSONL log per run
that records every agent step (tool name, arguments, short result summary), so a run can be replayed and
shown in the video. The agent's queries can vary between runs: the cache is keyed by query/URL, and the
v1-vs-v2 comparison must mention any difference caused by the agent choosing different queries.

## 10. Eval, v1 -> v2

- My hand labels exist already (I made them before seeing any output). I will put them in
  `eval/my_labels.csv`. Never use them as an input to the pipeline, and never tune prompts or rules to
  a specific company's label.
- Run v1, save to `runs/v1/`. Compare with my labels (`evaluate.py`: per-company match table + accuracy).
- I pick ONE failure. Fix it generically, run v2 on the SAME cache, save to `runs/v2/`.
- v1 (2026-12-11, gemini-3.8-flash): 9/10 match. Failure picked: C07 Mercury Warm vs Hot. Cause (log):
  identity research used 10 of the 14 shared searches, so signal research ran out before it could
  confirm the CRO hire. Fix: `max_identity_searches = 6` (code only, prompts unchanged, so every
  company below the cap replays v1 exactly; only Mercury reached it). Known failures left for
  DESIGN.md: Synopsys' Warm rests on shareholder lawsuits labelled `investigation`; a "Company
  Secretary and Compliance Officer" labelled a senior hire (Ola Electric; Hot via SEBI anyway).
- v2 (2026-12-11, same cache, 5 companies in parallel): 10/10 match. Mercury Warm -> Hot (own-site
  acquisition of Central confirms a strong signal; OCC/FDIC bank approvals found too). 8 companies
  replayed v1 exactly (same tokens, URLs, tiers). Revolut diverged at step 29: a page that timed out in
  v1 loaded in v2 (network failures are deliberately not cached, so they can be retried); its tier stayed
  Hot. Every web quote in the deliverable was re-checked against its cached page: 0 problems.
  Synopsys' lawsuits as `investigation` (weak) was accepted as a deliberate choice (governance
  litigation is a weak signal), not a failure.
- Bug fix after v2 (internal only, not in the submission docs by the user's choice): a live demo run
  had the agent call record_entity again during signals (a late Discover link), which ended the step
  early (no record_evidence) and the late link was never checked, so Capital One came out Cold.
  Fix: record_entity ends the step only during identity (later calls keep the update and the agent
  carries on), and runner re-runs check_identity after signals when the entity changed. v1/v2 never
  called record_entity twice; a full v2 replay with the fix was identical (tiers, Leads, Claims, Eval,
  Trace except seconds). Test: test_identity_corrected_during_signals_keeps_the_step_open.
- Second bug fix after v2 (internal only): a live demo made Capital One Hot. The agent left Discover out of
  record_entity, the identity results said only "Discover" (too short to flag), and the agent recorded the
  Discover acquisition only as an acquisition_completed event. Fix (code, no AI): `acquired_customer` in
  runner.py turns any verified acquisition_completed claim whose quote names a CRM Customer into a
  customer link (Relation.ACQUISITION), so the company is Disqualified. Only used when no link was
  found otherwise. v2 replay identical; test test_a_verified_acquisition_of_a_customer_disqualifies.
- Milestone 5 done: `ravi_kasaudhan/DESIGN.md` (300 words by `wc -w`, exactly 3 headings),
  `code/README.md`, `make eval` (`evaluate.py`: table, accuracy, changed and worse companies),
  `make zip` (builds `ravi_kasaudhan.zip` next to the folder; excludes .env, .venv, cache, caches;
  warns if video.mp4 is missing). Remaining: the video (user records it), then `make zip`, then rotate keys.
- Report both runs. The fix must not make any other company worse: show the comparison.
- Keep the fix as a clean, small diff (ideally a prompt file or one rule) so it is easy to show in the video.

## 11. Engineering standards

- Typed code, small functions, docstrings where useful. No dead code.
- No API keys in code or committed files. `.env` is gitignored. The submission zip must exclude `.env`,
  `.venv/`, `cache/`, `__pycache__/`, `.pytest_cache/` (a `make zip` target does this; README says so).
- Errors: catch per page/per company, log, count in trace, keep going. One bad page never crashes the run.
- Deterministic where possible: LLM/search/page cache, sorted outputs.
- Tests for: quote verification, date window, tier rules, CRM matching, injection scanner, and the
  agent loop with a fake LLM (budget cap stops it; a run without `finish` is handled).
- README: setup, `.env`, one command (`make run` or `lead-agent --run v2`), how to run a subset, how to run tests,
  and that the run date is pinned to 2026-12-10 by default (override with `--run-date`).

## 12. How to work with me

- I need to understand and defend every design choice in an interview. Explain WHY briefly when you make
  a non-obvious decision.
- Build in milestones and stop for me to check after each:
  1. scaffold + schemas + config + factory + CRM check + tests (no network)
  2. search + fetch + cache + the agent loop and tools + trace, on one company
  3. verify + tiering on all companies -> v1 results.xlsx
  4. evaluate.py, then the v2 fix
  5. DESIGN.md draft (<= 300 words) and README
- Decided: Gemini (`gemini-3.8-flash` by default) + Tavily. Keys live only in `code/.env` (gitignored).

## 13. Optimization branch (after submission)

Goal: less context, shorter prompts, cleaner and faster code, at most 10 web searches per company. The
tier rules (section 7) are unchanged, except that a doubtful event date is now questioned (below).

**Limits per company:** 10 searches and 10 page reads, including the ones code runs; step 1 may use at most
3 of each, so two merged rows still fit in 10. 12 turns and 180 s per step, 250k tokens.

**Context**
- The two steps are separate conversations. Step 2 starts from facts code writes from `record_entity`, so
  nothing step 1 read is sent again (replaces `forget_inputs`).
- A conversation is append-only: text is trimmed before it goes in, never edited after. Gemini bills an
  unchanged beginning at a tenth of the price (implicit caching), and editing history would break that.
  `cached_tokens` is tracked and priced.
- `agent/excerpt.py` cuts a page over 5,000 characters to its opening plus the most relevant paragraphs
  (signal words, the company's name, a year in the window; in step 1 also customers' names). Quotes are
  still checked against the full page. Tested on all 64 quotes v1 and v2 recorded: none lost. There is no
  `offset` any more.
- Search results already shown are not listed again. Each step gets only its own tools, with slim schemas.
- There is no `finish` tool: recording the answer ends the step, which saves one full-context call.
- Prompts: fixed instructions first, company facts last.

**Speed**
- All tool calls of one turn run at the same time; results are handled in call order, so replays are exact.
- Rows with the same website are merged right after identity, so signals are researched once (Razorpay).
- HTML and PDF parsing runs in a thread. One `httpx.AsyncClient` serves Gemini, Tavily and page reads.
- `tavily-python` is gone (it was one POST request). The SDK does the retries; we only retry a connection
  that drops mid-reply, which the SDK does not.

**Quality**
- Thinking: low for identity, medium for signals. Low for both was cheaper but made Synopsys Hot twice, from
  the date of an article retelling a deal that closed in July 2025.
- `states_date` in `verify.py`: if only the publication date supports an event date inside the window, the event is
  kept as undated and the agent is asked once to check it against the other pages it read. A hard rule was
  tested offline and rejected: it also dropped real same-day news (Razorpay went from Hot to Warm).
- Opening signal searches name the company with its website, `Mercury (mercury.com)`, to avoid namesakes.
- Evidence is verified once, when recorded. Stopping at a limit without recording can no longer be Cold.
- A customer link is one thing now: `CrmMatch.proof`. `Link` and `Identity.link` are gone.

**Code layout changes:** `context.py` (what a run shares, and `open_clients()`; replaces `factory.py`) and
`agent/excerpt.py`; `Toolbox` with `IdentityTools` and `SignalTools`; `Pipeline` class in `runner.py`.
Tests: `fakes.py` is the offline world, `test_pipeline.py` covers whole runs.

**Measured (live, gemini-3.8-flash, all 10 companies)**
- Two trial runs: 10/10 and 10/10 against the labels, 552k and 559k tokens. Final run `runs/opt`: 9/10, 641k
  tokens, $0.84 ($1.30 without the cache discount), 2.5 minutes with 5 companies at a time. v2 was 1.55M
  tokens and $2.78 at the same prices (its cached tokens were not recorded).
- The trials ran before identity's share went from 4 to 3 searches and before old dates stopped being
  questioned; the final run includes both.
- The miss is C09 Synopsys: Hot by rule 6 from two real weak signals (sale of its ARC processor business,
  2026-06-02; an Ethics & Compliance director opening, 2026-03-09). Not tuned away. Open question for the
  user: is the label out of date, or is "2 weak signals in different areas = Hot" too generous?
- Time per company fell only a little (661 s in total for v2, 544 s now): thinking takes most of it. The
  default is now 8 companies at a time; trials ran 20 at once without rate-limit errors.

**Rules for this branch**
- v1 and v2 cannot be replayed here (the prompts changed); they replay on `main`.
- Runs vary: judge a prompt or thinking change on several live runs, never on one, and never tune to a label.
- `make run` names the run `v2` and overwrites `ravi_kasaudhan/results.xlsx`, the submitted file. Use
  `--run opt` or another name.
- Hold the Mac awake for live runs (`caffeinate -i`): idle sleep cuts the connections.
