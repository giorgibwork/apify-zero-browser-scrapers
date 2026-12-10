# Website Bug Audit & Lead Enricher — Outbound-Ready Website Audits in Seconds

Turn any list of domains into **concrete, sellable bug lists plus direct contacts** — **zero headless Chrome**, **<64 MB RAM** of actual working set, no proxies, no browser farm.

Built for **Web Design Agencies, SEO Agencies, Clay, n8n, Make, and outbound lead-gen teams** who pipe Google Maps, Companies House, or CRM domain lists straight into this enricher and leave with a per-site reason to email.

## The problem with "we noticed your website"

Generic audits ("your site could be better") get deleted. This actor returns **evidence**: a broken certificate, a missing mobile viewport, a WhatsApp link that only works inside one country, an end-of-life PHP version, a homepage with nowhere to book. Every item ships with a one-line `salesHook` that names the top flaw — your first cold-email line, written for you.

## What you get per URL

- **Audit:** `httpStatus`, `sslStatus` (`OK` / `BROKEN` / `HTTP_ONLY`), `ttfbMs`, `pageTitle`, `phpVersion`, `copyrightYear`
- **Bug score:** `bugScore` (0–100, weighted) + `bugsCount` + pipe-separated `issuesSummary` — `SSL_BROKEN`, `HTTP_ONLY`, `NO_MOBILE_VIEWPORT`, `MOBILE_ZOOM_LOCKED`, `EOL_PHP`, `BROKEN_WHATSAPP_07`, `NO_TAP_TO_CALL`, `NO_HOME_BOOKING_OR_FORM`, `STALE_COPYRIGHT`, `SLOW_LOAD`
- **Contacts (homepage + `/contact` fallback):** `email`, `phone`, `instagram`, `whatsapp`, `linkedin` — junk filtered (Wix/Sentry/WordPress/example/image-extension artefacts)
- **Outreach:** `salesHook` — one factual line referencing the site's top detected issue

Broken SSL ≠ dead lead: strict TLS is tried first, then the actor retries unverified / over HTTP so the HTML bugs and contacts are **still extracted** and flagged `sslStatus: BROKEN`.

## Example Input

```json
{
  "urls": ["https://example.com", "https://www.python.org", "https://www.iana.org"],
  "checkContactPage": true,
  "maxConcurrency": 8,
  "timeoutSeconds": 10
}
```

Bare domains work too — `acme-plumbing.co.uk` gets `https://` added.

## Example Output

```json
{
  "inputUrl": "https://acme-plumbing.co.uk",
  "finalUrl": "https://acme-plumbing.co.uk/",
  "domain": "acme-plumbing.co.uk",
  "httpStatus": 200,
  "sslStatus": "BROKEN",
  "ttfbMs": 312,
  "pageTitle": "Acme Plumbing | Plumber in Leeds",
  "bugScore": 55,
  "bugsCount": 4,
  "issuesSummary": "SSL_BROKEN|NO_MOBILE_VIEWPORT|BROKEN_WHATSAPP_07|NO_TAP_TO_CALL",
  "phpVersion": "7.4.33",
  "copyrightYear": 2019,
  "email": "hello@acme-plumbing.co.uk",
  "phone": "+44 113 496 0000",
  "instagram": "https://www.instagram.com/acmeplumbingleeds/",
  "whatsapp": "https://wa.me/07123456789",
  "linkedin": "",
  "salesHook": "acme-plumbing.co.uk has a broken SSL certificate — browsers warn visitors away; fixing HTTPS alone could recover lost trust and traffic.",
  "auditedAt": "2026-12-09T10:15:00Z"
}
```

## Pipeline-ready: Google Maps / Companies House → bugs → booking

1. Scrape a niche + city with a Google Maps or Companies House actor → domain list.
2. Feed the domains into this actor (Clay table, n8n/Make HTTP module, or Apify API).
3. Sort by `bugScore` desc, filter `bugsCount > 0`, personalise with `salesHook`, send via your sequencer.
4. "Your WhatsApp link doesn't work for customers abroad and your certificate is expired — fixed price, done this week" beats "improve your website" every time. That hook *is* the wedge into redesign, SEO, hosting-migration and care-plan retainers.

## Why zero-browser wins

- **10–100x cheaper than Chromium actors:** direct `httpx[http2]` + lxml parsing, bodies capped per page — no 512 MB–4 GB browser instances, no waiting for JS hydration.
- **Fast at list scale:** concurrent audits (up to 25), per-request timeouts, one `/contact` fallback only when the homepage has no email.
- **Pay-per-result friendly:** charges one `result` event per audited URL, safely wrapped so billing config can never kill a run.
- **Deterministic:** the same HTML always yields the same flags — no flaky screenshots, no LLM hallucinated "issues".

## Who this is for

- **Web design agencies** — find local businesses with broken mobile/booking setups before competitors do.
- **SEO agencies** — technical-audit talking points (HTTPS, speed, viewport) attached to a real contact.
- **Clay / n8n / Make / outbound teams** — a waterfall enrichment step that adds *intent evidence*, not just an email address.

## Limits, honestly

- Server-rendered HTML only — JavaScript-injected content (SPAs, widget-loaded phones) can be missed; the homepage + `/contact` HTML is what's audited.
- `bugScore` is a transparent weighted heuristic (SSL 25, HTTP-only 20, EOL PHP / no viewport 15, …), capped at 100 — sort by it, don't worship it.
- Contacts are extracted, not verified-deliverable-checked; run your usual verification step downstream.
