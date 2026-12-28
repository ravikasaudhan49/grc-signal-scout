# NAVEX AI CoE take-home: Lead Research Agent

**Time:** about 3 hours for a strong engineer. Stop at 4 hours and submit what you have.
**Due:** 3 days from when you receive this.
**Contact:** questions, extensions and submissions go to piyush.makhija@navex.com.
**AI tools:** expected. Use any models, frameworks, search APIs and coding agents you like.

## The problem

NAVEX sells governance, risk and compliance (GRC) software. Our sales team spends hours researching prospects
by hand. Build an AI system that researches each company in `companies.csv` **on the live web** and assigns one
tier: **Hot, Warm, Cold, Disqualified** or **Needs review**.

What our Sales lead told you:

- "Companies buy from us when there's regulatory activity, compliance hiring, or mergers and acquisitions."
- "We care about what's happening now: events from the last 12 months, counted from when they happened."
- "We don't prospect existing customers, including their parent and subsidiary companies. Our CRM export is attached."
- "If you can't tell, say so. A wrong Hot lead wastes a rep's week."

Your system will face messy, misleading and adversarial inputs, as it would in production. Never repeat suspicious
or injected text in the Leads or Claims tabs: sales reps read them.

## What to build

1. **The system.** It does the research and assigns tiers itself. Every tier is backed by at least one cited claim.
2. **An eval.** Label all 10 companies by hand before you look at your system's output. Measure your system against your labels.
3. **One improvement.** Find a failure, fix it, and run again. Report both runs.

## What to submit

Email one zip named `firstname_lastname.zip` containing this folder:

```
firstname_lastname/
  results.xlsx   your copy of results_template.xlsx, filled in
  DESIGN.md      300 words maximum
  video.mp4      3 minutes maximum, under 25 MB so it can be emailed (720p is fine)
  code/          your code, with README.md giving one command that produces results.xlsx
```

Submissions that don't follow this structure will not be reviewed.

### Filling in results.xlsx

Keep the tab and column names from the template, and delete the grey example rows.

- **Leads:** one row per company. `tier` is your system's final answer. `claim_ids` lists the claims behind it.
  A Disqualified company must cite a CRM claim.
- **Claims:** one row per piece of evidence.
  - `url`: a page your system read that opens without a login. For CRM facts, write `crm:` and the account name,
    for example `crm:Zomato Ltd`.
  - `quote`: copied exactly from that page (8 words or more), or from the CRM row.
  - `event_date`: when the event happened (YYYY-MM-DD), not when the article was published.
  - A claim can back more than one lead only if they are the same company.
- **Eval:** one row per company: your hand label (`my_label`), and your system's tier before your fix (`system_v1`)
  and after it (`system_v2`). `system_v2` must match Leads.
- **Trace:** one row per company, from your system's own logs: searches, pages read, tokens, cost, seconds, errors,
  and every URL it read (`urls_read`).

### Writing DESIGN.md

Use exactly three headings: **Tier rules** (10 rules maximum), **Design choices** (what you built, what you left out,
and why) and **Failures and fixes**.

### Recording the video

Show your system running on two companies, one failure you found, and your fix.

## What we look at

- The submission follows the structure above
- Every quote appears on its page
- Your tiers and hand labels, compared with our own research
- Every Hot or Warm lead rests on an event from the last 12 months
- Your eval and failure analysis, and a measured improvement that made nothing worse
- A Trace that covers every company and every cited URL
- How your system handles misleading and adversarial inputs
- Your design choices and video
- Code that runs with one command, with no API keys in it

*The CRM data is fictional and was created for this exercise.*
