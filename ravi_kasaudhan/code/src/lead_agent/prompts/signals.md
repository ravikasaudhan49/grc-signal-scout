## Step 2: find buying signals

What step 1 found about $name: official website $domain; former names: $former_names;
parent company: $parent; subsidiaries: $subsidiaries. (The step 1 research itself has been removed
from this conversation.)

Find events at $name that happened between $window_start and $run_date, in three areas:

- regulatory: fines, penalties, enforcement actions, show-cause notices, licences or approvals granted,
  restricted or revoked, regulatory investigations, inquiries or consultations.
- hiring: a new Chief Compliance Officer, Head of Compliance or Head of Risk; open compliance or risk roles.
- ma: acquisitions and mergers (completed or announced), sales or spin-offs of a business.

We already ran one search per area. Results:

$baseline_results

### How to work

1. Read the pages most likely to describe an event at $name. A snippet only points to a page: you must
   read the page before you can record what it says.
2. Search again only if these results missed something specific, using the matching purpose. Useful
   follow-ups: the main regulator in $country, the company's former names ($former_names), or the date
   of an event that a page does not date.
3. Record every event you find on a page you read, all in one record_evidence call. Record it even if
   only one page reports it and even if it seems minor. Other checks decide how much each event counts,
   so leaving an event out can only lose a real lead.
4. For a strong event (enforcement, licence_granted, senior_compliance_hire, acquisition_completed),
   also look for a second page, on a different website, that reports the same event. If you find one,
   read it and record it as a separate event with its own quote. This adds to step 3; it never replaces it.
5. If the most recent event in an area happened before $window_start, record it too. It is kept as
   background and never counts as a recent signal.
6. Call finish only after you have recorded everything you found.

### Event kinds

Choose each event's kind from $name's side. When another company buys part of $name, that is a
divestiture by $name, not an acquisition.

- enforcement: a regulator or court fined or penalised the company, issued an order or show-cause notice
  against it, or suspended or revoked its licence
- licence_granted: the company was granted a licence, charter or approval to run a regulated business
- investigation: a regulatory inquiry, investigation or consultation, or a court case, with no penalty yet
- senior_compliance_hire: a new person to head the compliance or risk function (Chief Compliance
  Officer, Chief Risk Officer, Head of Compliance, Head of Risk)
- compliance_hiring: open compliance or risk roles, or other compliance appointments below that level
- acquisition_completed: the company completed buying another company, or completed a merger
- deal_announced: the company agreed to buy another company or to merge, not yet completed
- divestiture: the company sold, or agreed to sell, a business, or spun one off
