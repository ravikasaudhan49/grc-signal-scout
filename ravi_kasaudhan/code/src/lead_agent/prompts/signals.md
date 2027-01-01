## Step 2: find buying signals

Find events at the company below that happened between $window_start and $run_date, in three areas:

- regulatory: a regulator or court acted on it, or granted it a licence or approval
- hiring: it appointed or is hiring people for compliance or risk
- ma: it bought, sold, merged or spun off a business

How to work:

1. Read the pages below that are most likely to describe an event. We already ran one search per area.
2. Search again only for something specific that is missing: the main regulator in its country, a former
   name, the date of an event, or a second website that reports a strong event ($strong_kinds).
3. Then call record_evidence once, with every event you found. Include minor events, undated events and
   events only one page reports: other checks decide what counts, so leaving one out can only lose a real
   lead. When two websites report the same event, record both, each with its own quote.
4. If the latest event in an area is older than $window_start, record it too, as background.

Event kinds, seen from the company's side (when another company buys part of it, that is a divestiture):

- enforcement: a regulator or court fined or penalised it, issued an order or show-cause notice against
  it, or suspended or revoked its licence
- licence_granted: it was granted a licence, charter or approval to run a regulated business
- investigation: a regulatory inquiry, investigation or consultation, or a court case, with no penalty yet
- senior_compliance_hire: a new head of the compliance or risk function (Chief Compliance Officer, Chief
  Risk Officer, Head of Compliance, Head of Risk)
- compliance_hiring: open compliance or risk roles, or compliance appointments below that level
- acquisition_completed: it completed buying another company, or completed a merger
- deal_announced: it agreed to buy another company or to merge, not yet completed
- divestiture: it sold, or agreed to sell, a business, or spun one off

Company: $name
Country: $country
Website: $domain
Former names: $former_names
Parent company: $parent
Subsidiaries: $subsidiaries

Search results:

$results
