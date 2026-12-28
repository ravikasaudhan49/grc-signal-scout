# Video script (about 2:50, the brief allows 3:00)

The brief asks the video to show three things: **the system running on two companies, one failure, and
the fix**. The slides explain; the live run proves it works.

About 410 spoken words. Rehearse once with a timer and aim for under 2:50.

## Before you record

Open these:
1. The slide deck. You use slides 1, 2, 3, 6 and 7.
2. A terminal in `ravi_kasaudhan/code`.
3. Your editor, with `src/lead_agent/config.py` and `src/lead_agent/agent/tools.py` open at the fix.

The demo is a live run with its own empty cache: about a minute, about $0.20. A live result can differ
from the submitted one. If it does, say what happened. For a practice run first, use a different folder
(for example `CACHE_DIR=/tmp/demo-practice`), because reusing a cache folder replays it.

## Scene 1 (0:00 to 0:10), slide 1

> Hi, I'm Ravi. This is the lead research agent I built for NAVEX. It looks up ten companies on the
> live web and tiers each one. The AI researches, but code makes every decision.

## Scene 2 (0:10 to 0:45), slide 2: the two research steps

Point at the Identity card, then the Signals card.

> We research each company in two steps. First, we figure out who the company is. We look up its
> website, its old names and who owns it. If it turns out to be one of our customers, or owned by one,
> we stop right there.
>
> Second, we look for buying signals, like fines, compliance hires and deals from the last year. The
> AI reads the pages and notes each event with a quote and a date. Then code checks that the quote is
> really on the page, and picks the tier.

## Scene 3 (0:45 to 1:00), slide 3: design choices

> I didn't use an agent framework, so every tool call is easy to see and log. The model never sets a
> tier, since it can misread a page or get tricked by one. And everything is cached, so after a fix I
> can show that nothing else changed.

## Scene 4 (1:00 to 1:35), terminal: the system running on two companies

Run (live, with an empty cache). Speed up the wait in editing:
```bash
CACHE_DIR=/tmp/demo-live .venv/bin/lead-agent --run demo --companies C04,C08
```

> Let me run it live on two companies, Swiggy and Capital One.

When the summary prints, read the Capital One line that matches.

If Capital One prints **Disqualified**:

> Capital One stops early. Code noticed Discover, one of our customers, in its search results. The agent
> found a news page saying Capital One owns Discover, so it's Disqualified.

If Capital One prints **Needs review**:

> Capital One stops early. The agent said Capital One owns Discover, one of our customers, but it didn't
> prove it with a page. So code won't disqualify it on the AI's word alone, and flags it for review.

Then, for Swiggy:

> Swiggy comes out Hot. The food-safety regulator took action against it, and it agreed to sell one of
> its businesses.

## Scene 5 (1:35 to 1:50), Swiggy's reason line, then slide 6: injected text

Point at Swiggy's reason line in the printed summary (or in `runs/demo/results.xlsx`, Leads tab).

> Swiggy's CRM note is a trap. It tells any AI reading it to mark Swiggy as Hot. Notes never reach the
> model, and a scanner checks everything before it's written to the sheet. So the reason line has
> nothing from the note.

## Scene 6 (1:50 to 2:15), slide 7: the failure

> I labelled all ten companies by hand before looking at any output. The first version matched nine.
> It called Mercury Warm, but I'd labelled it Hot. The log showed why. Mercury shares its name with a
> chemical element and other companies, so the agent used ten of its fourteen searches working out which
> Mercury it was. Only four were left for signals.

## Scene 7 (2:15 to 2:45), editor, then terminal: the fix

Show `max_identity_searches: int = 6` in `config.py` and the four lines in `web_search` in `tools.py`.

> The fix is one setting and four lines. Identity research now gets at most six searches. I didn't touch
> any prompt, so the other companies replayed the first run exactly.

Run:
```bash
make eval
```

> In the second run, Mercury comes out Hot, from its own blog post about buying a payroll company. That's
> all ten labels matched, and no other company got worse. Thanks for watching.

## After recording

Make it small enough to email (720p, under 25 MB):
```bash
ffmpeg -i raw.mov -vf scale=-2:720 -c:v libx264 -crf 28 -preset slow -c:a aac -b:a 96k ../video.mp4
```
Remove the demo run so it does not end up in the zip, then build the zip:
```bash
rm -rf runs/demo /tmp/demo-live /tmp/demo-practice
make zip
```

## If asked more in the interview (not for the video)

- **Why Tavily:** a search API made for agents, returning clean results with a date filter. It sits
  behind a small interface, so it can be swapped.
- **Why our own page fetching:** quotes must match the text we actually read, not a search snippet or
  a summary from another service.
- **Why Gemini 3.8 Flash:** about $1.44 for ten companies. Flash-Lite was cheaper but finished without
  reading any page in test runs.
- **Left out on purpose:** a second search provider and fallback page fetchers. A blocked page sends a
  company to Needs review, never to a guess.
