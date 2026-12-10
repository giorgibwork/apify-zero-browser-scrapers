# UK Companies House Scraper

Extract structured, outbound-ready UK company leads from the official **Companies House** public web register in seconds — **zero headless Chrome**, **128–256 MB RAM**, **no API key**, and **no paid proxies required**.

Built for **UK B2B lead generation**, **KYB / due diligence**, **Clay**, **n8n**, **Make**, and **Zapier** workflows.

## What You Get Per Company

- **Company Name** & **Company Number** (the stable UK KYB key)
- **Company Status** (Active, Dissolved, Liquidation…) with an `activeOnly` filter
- **Company Type** (Private limited Company, LLP, PLC…) & **Incorporated On** date
- **Registered Office Address**
- **SIC Codes** with descriptions (e.g. `86230 - Dental practice activities`) — perfect for firmographic targeting
- **Active Directors** (up to 5 active officer names, comma-separated) & **Officer Count**
- **Companies House Profile URL** & **Scraped At** timestamp

## Example Input

```json
{
  "queries": ["dental clinic"],
  "maxItems": 25,
  "includeOfficers": true,
  "activeOnly": false
}
```

- `queries` — one or more Companies House search keywords. Results are de-duplicated by company number across queries and pages.
- `maxItems` — maximum companies to return (1–500, default 5).
- `includeOfficers` — fetch each company's officers page for active directors (default `true`; set `false` for a faster, lighter run).
- `activeOnly` — only return companies whose status is **Active** (default `false`).

## Example Output

```json
{
  "companyName": "ACE DENTAL CLINIC LTD",
  "companyNumber": "14958636",
  "companyStatus": "Active",
  "companyType": "Private limited Company",
  "incorporatedOn": "24 June 2023",
  "registeredAddress": "1 Woodstock Road, Firswood, Manchester, Lancashire, United Kingdom, M16 0HR",
  "sicCodes": "86230 - Dental practice activities",
  "activeDirectors": "AKRAM, Hamza",
  "officerCount": 1,
  "profileUrl": "https://find-and-update.company-information.service.gov.uk/company/14958636",
  "scrapedAt": "2026-12-09T12:00:00Z"
}
```

## Use Cases

- **UK B2B lead gen & outbound**: keyword-search Companies House for clinics, agencies, trades or consultancies, then enrich the director names in Clay / waterfall tools.
- **KYB & due diligence**: verify a prospect's legal name, company number, status, type, incorporation date, registered address and SIC activity before onboarding.
- **Clay / n8n / Make automations**: `queries: ["dental clinic"]`, `maxItems: 50` → feed `companyNumber` + `activeDirectors` straight into enrichment, CRM dedupe and personalised outreach steps.
- **Market sizing by SIC**: pull a niche (e.g. `86230 - Dental practice activities`), filter `activeOnly=true`, and count reachable UK firms.

## Why Use This Actor Over Browser Scrapers?

- **10x cheaper compute**: runs on 128–256 MB RAM with direct HTTP + lxml parsing (no Chromium, no browser farm).
- **Official public data, no API key**: hits the public Companies House web register directly — nothing to sign up for, no API quota.
- **Template-proof parsing**: skips the Mustache placeholder `<li>` (`{{url}}` / `{{{title}}}`) baked into the search page and only parses real results with genuine `/company/<number>` links.
- **Fast enough for Apify's health check**: the prefilled defaults (`dental clinic`, 5 items, officers on) finish in under 10 seconds.
- **Direct Clay / n8n / Make ready**: clean, flat, normalised fields — ready for waterfall email enrichment and KYB checks.
- **Pay-Per-Event friendly**: predictable per-record pricing (`result` event, charged once per company pushed).
