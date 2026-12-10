# UK Gov Tenders & Contracts Scraper

Live UK public-sector tender leads — buyer name, contact email & phone, contract value, deadline and CPV codes — from **both official UK Government OCDS APIs** in seconds. **Zero headless Chrome, zero CAPTCHA, zero proxy, zero API key, 128–256 MB RAM.**

Built for **UK B2B sales teams, GovTech, construction / IT / consulting bid teams**, and outbound pipelines in **Clay, n8n and Make**.

## Sources (official, free, no key)
- **Contracts Finder OCDS API** — `contractsfinder.service.gov.uk/Published/Notices/OCDS/Search` (low-value & below-threshold notices; buyer contacts on ~100% of notices)
- **Find a Tender Service (FTS) OCDS API** — `find-tender.service.gov.uk/api/1.0/ocdsReleasePackages` (high-value UK public tenders above thresholds)

Both are open-data JSON feeds published by the UK Government. This Actor follows each feed's `links.next` cursor until your `maxItems` cap — no browser, no scraping workarounds, no bot walls.

## What You Get Per Tender
- **OCID, Notice ID & Source** (Contracts Finder / Find a Tender) plus a direct **Notice URL**
- **Title, status & stage** (tender / planning / award / contract)
- **Buyer name** — the public authority or organisation behind the notice
- **Contract value in GBP** (`valueGbp` + `currency`), published date & **deadline date**
- **Region & postcode** of the buyer
- **CPV codes** (Common Procurement Vocabulary) for sector targeting
- **Buyer contact name, email & phone** (from the buyer's `contactPoint`) — outbound-ready, no enrichment waterfall needed
- **Description snippet** for fast qualification in Clay / your CRM

## Example Input
```json
{
  "source": "both",
  "keyword": "construction",
  "publishedFrom": "2026-11-25",
  "minValueGbp": 50000,
  "maxItems": 100
}
```
Defaults (and the Apify health-check prefill) are deliberately safe: `source=contracts_finder`, no keyword, `maxItems=10`. Leave `publishedFrom` empty and it **auto-defaults to 14 days ago (UTC)** — so scheduled runs and health checks never go stale and never return zero results just because the calendar moved.

| Input | Type | Default | Notes |
|---|---|---|---|
| `source` | enum `both` \| `contracts_finder` \| `find_a_tender` | `contracts_finder` | Pick FTS for high-value tenders only |
| `keyword` | string | `""` | Case-insensitive filter on title, description & buyer (e.g. `cyber`, `cleaning`, `NHS`) |
| `publishedFrom` | string `YYYY-MM-DD` | `""` → 14 days ago | Server-side on Contracts Finder, client-side on FTS |
| `minValueGbp` | integer | `0` | Minimum contract value in GBP; `0` = any value |
| `maxItems` | integer 1–1000 | `10` | Hard cap on records returned |

## Example Output
```json
{
  "ocid": "ocds-b5fd17-e27262d2-55c7-47cb-acb2-8296955a3ec7",
  "noticeId": "C4N124968917",
  "source": "contracts_finder",
  "title": "Survey Data Processing",
  "status": "active",
  "stage": "tender",
  "buyerName": "Ferrovial BAM Rail Systems",
  "valueGbp": 25000,
  "currency": "GBP",
  "publishedDate": "2026-12-09T15:40:02Z",
  "deadlineDate": "2026-12-23T17:00:00Z",
  "region": "London",
  "postcode": "NW1 2ND",
  "cpvCodes": ["71355000", "71315300", "79311000"],
  "contactName": "David Roberts",
  "contactEmail": "david.roberts2@bam.com",
  "contactPhone": "07345734383",
  "descriptionSnippet": "FBRS JV is seeking a survey data processing software solution...",
  "noticeUrl": "https://www.contractsfinder.service.gov.uk/Notice/1e88c012-cb34-4bad-8f1c-bb3b49c4d10b",
  "scrapedAt": "2026-12-09T15:43:26Z"
}
```

## Use Cases
- **Bid teams (construction, IT services, consulting, facilities):** filter by CPV + keyword + minimum value, sort by deadline, and route fresh notices straight into your pipeline before competitors see them.
- **GovTech & B2B sales:** monitor named buyers/accounts (keyword = buyer name) and get the procurement contact's real email & phone in the same record — no waterfall enrichment spend.
- **Clay:** pipe the dataset into a table, qualify with AI on `descriptionSnippet`, and enrich/outreach from `contactEmail` & `contactPhone`.
- **n8n / Make:** schedule this Actor daily (the 14-day auto-window keeps it evergreen), filter on `minValueGbp`/CPV, then push to HubSpot/Salesforce/Slack/Telegram for the bid/no-bid chat.

## Why Use This Actor Over Browser Scrapers?
- **Official APIs, not pages:** structured GBP values, ISO deadlines and buyer `contactPoint`s straight from the OCDS release — no HTML parsing breakage, no selectors to rot.
- **10x cheaper compute:** direct `httpx[http2]` JSON calls on 128–256 MB RAM — no Chromium, no proxy rotation, no CAPTCHA solvers.
- **Pay-Per-Event friendly:** predictable per-record pricing (`result` event, charged once per tender pushed).
- **Fresh by construction:** empty `publishedFrom` always means "last 14 days", so your n8n/Make schedule never silently decays to zero rows.

## Notes & Limits
- Tender `valueGbp` comes from `tender.value`, falling back to the first award's value, then the first contract's value; some planning notices publish no value (`null`).
- `contactPhone` is present on roughly 1 in 4–5 notices; `contactEmail` is present on nearly all. Empty means the buyer didn't publish one.
- Contacts are published procurement contacts from official notices — use them for legitimate bidding/outreach.
