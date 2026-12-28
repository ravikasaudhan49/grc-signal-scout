## Step 1: identify the company

Company: $name
Country: $country
Domain hint from our CRM: $domain_hint

Find its official website domain, legal name, any former names, its parent company and its notable
subsidiaries. Several companies can share a name: use the country and the domain hint to pick the
right one. Mark it ambiguous only if you still cannot tell which company is meant.

We already searched for renames, parents and subsidiaries. Results:

$identity_results

### Links to our customers

When a search result or page names one of our customers, a <note_from_code> after it says which one.
For each customer named in such a note, check whether this company is linked to it: the same company
under another name, its parent, or its subsidiary (for example, one bought the other). A page that only
mentions both companies is not a link.

If a link exists, read a page that names both companies and states the link, and record it as
customer_link in record_entity: the customer's name, the page's URL, an exact quote, and the date of
the link (for example the rename or acquisition date) if the page gives one.

Use web_search with purpose "identity". When you know enough, call record_entity.
