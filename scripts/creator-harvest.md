# Reading the Creator Connections marketplace

Creator Connections has no public API, and the on-screen list is a
ReactVirtualized grid that renders ~28 cards and does not fetch more on scroll.
Scraping the page is a dead end. The page's own endpoint is not.

## The endpoint

    POST https://affiliate-program.amazon.com/connect/api/campaign/search

Same-origin, cookie-authenticated. It must be called from a tab already signed
in to Associates Central as the EBF account, with the headers the app itself
sends (it carries a session CSRF token). Capture those once by patching
`window.fetch` in the page, then replay.

Request body, abbreviated:

    {
      "filterOptions": {
        "campaignType": "BOUNTY_BOARD",
        "availableSlotsOnly": true,
        "statuses": ["SCHEDULED", "DELIVERING"],
        "campaignQualifiers": ["TOP_BRAND"],
        "providingSamplesOnly": false,
        "commissionPercentageFilters": [],
        "interestTags": [...], "campaignBrowseNodes": [...]
      },
      "sortOptions": {...},
      "pageNumber": 1,
      "pageSize": 30,
      "nextToken": null
    }

Response:

    { "responses": [ { "campaignsByBrand": { "ALL": [ ...campaign ] },
                       "totalResults": 1094,
                       "nextToken": "..." } ] }

Page by feeding `nextToken` back in. 30 per page; 1,094 took 37 pages at a
350 ms delay. Each campaign carries `brandName`, `campaignName`, `campaignId`,
`campaignAsins`, `remainingBudget`, `totalBudget`, `fullyClaimed`,
`providingSample`, `campaignQualifiers` and a commission-rate field.

## What actually filters

Measured 30 Dec 2026:

| filter | result |
|---|---|
| nothing | 1,205,870 |
| `campaignQualifiers: ["TOP_BRAND"]` | **1,094** |
| TOP_BRAND + the UI's `hasDeals=true` | 1,094 — no change |
| `providingSamplesOnly: true` (any brand) | **0** |

Two things follow.

**TOP_BRAND is the whole filter.** It is what separates Acer, Calvin Klein,
Disney, DEWALT and Meta from the Tankaneo/Gefyvcf/JJMY noise that fills the
default "Recommended" view. Nothing else in the UI moves the number
meaningfully.

**`providingSample` is not reliable.** The flag is false on every campaign in
the marketplace, yet 102 of the 1,094 advertise free product in the campaign
*title* — "Free Sample & 15% Commission" (CUPSHE), "SAMPLES AVAILABLE"
(CUSHIONAIRE), "12% Comm + Free Unit" (Honeywell), "10% Commission + Free Unit"
(TOPDON). To find gift campaigns, match the title text, not the flag.

## The standing rule this implements

Keep a campaign only if it is a real brand, pays extra, and has an actual deal
or coupon on it right now. Anything that is just a plain listing, with no
discount and no bonus, goes.

TOP_BRAND answers "real brand". The commission-rate field answers "pays extra".
The third test is not in this endpoint — it needs the live price feed, which the
site already has.

## What this does not do

It does not accept anything. Which campaigns to join is MJ's decision, and
accepting is a commitment to produce content under Amazon's campaign brief.
This file only reads.
