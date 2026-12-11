# Zero-Browser Apify Scrapers (`v2sx`) — Fast HTTP/2 & Public JSON APIs

Lightweight (`256 MB` RAM), zero-browser Python Apify Actors built for **Clay, n8n, Make, AI agents, and high-throughput data pipelines**. Every Actor uses native HTTP/2 + official/public JSON endpoints — **no Playwright/Puppeteer overhead, no proxy bloat, ~2–5 second runs**.

## Public Actors on Apify Store (all deployed & public; `PAY_PER_EVENT` monetization pending enablement — verified live 2026-12-11: 10 actors public, 1-3 test runs each, pricing not yet set)

| Actor | Target & Use Case | Avg Run | Store Link |
|---|---|---|---|
| **Shopify Products & Pricing Scraper** | Full catalog, SKUs, variant stock, prices, compare-at discounts, images & tags from any Shopify store | ~3s | [apify.com/v2sx/shopify-products-scraper](https://apify.com/v2sx/shopify-products-scraper) |
| **Substack Newsletter & Publication Scraper** | Full newsletter post archives (likes, comments, restacks, word count, paywall status) + topic publication search | ~3s | [apify.com/v2sx/substack-scraper](https://apify.com/v2sx/substack-scraper) |
| **Polymarket & Kalshi Live Odds Scraper** | Unified live Yes/No odds, implied probabilities, bid-ask spreads, 24h/total volume & liquidity | ~5s | [apify.com/v2sx/prediction-markets-scraper](https://apify.com/v2sx/prediction-markets-scraper) |
| **Y Combinator Companies & Startups Scraper** | Filter 5,000+ YC companies by batch, industry, keyword, hiring status & team size | ~4s | [apify.com/v2sx/ycombinator-companies-scraper](https://apify.com/v2sx/ycombinator-companies-scraper) |
| **Hacker News Stories, Show HN & Jobs Scraper** | Stories, Show HN launches, Ask HN, Who is Hiring jobs & comments via official Algolia HN API | ~4s | [apify.com/v2sx/hacker-news-scraper](https://apify.com/v2sx/hacker-news-scraper) |
| **UK Companies House Scraper** | Company search, status, SIC codes, registered address, incorporation date & active directors (no API key) | ~4s | [apify.com/v2sx/uk-companies-house-scraper](https://apify.com/v2sx/uk-companies-house-scraper) |
| **UK Gov Tenders & Contracts Scraper** | Live UK Contracts Finder & Find a Tender OCDS notices, buyer orgs, award values & CPV codes | ~4s | [apify.com/v2sx/uk-gov-tenders-contracts-scraper](https://apify.com/v2sx/uk-gov-tenders-contracts-scraper) |
| **Website Bug Audit & Lead Enricher** | Live mobile/SSL/viewport/tap-to-call/speed bug audit + direct email, phone & social extraction for agencies | ~5s | [apify.com/v2sx/website-bug-audit-lead-enricher](https://apify.com/v2sx/website-bug-audit-lead-enricher) |
| **GoodFirms B2B Agency Scraper** | Verified B2B dev/marketing agencies, hourly rates, team size, reviews & locations | ~5s | [apify.com/v2sx/goodfirms-b2b-agency-scraper](https://apify.com/v2sx/goodfirms-b2b-agency-scraper) |
| **Kwork Projects & Budgets Scraper (RU/EN)** | Active freelance buyer projects, budgets, categories & offer counts | ~4s | [apify.com/v2sx/kwork-ru-projects-scraper](https://apify.com/v2sx/kwork-ru-projects-scraper) |

## Quick Start (Python / cURL / n8n)

```bash
curl -X POST "https://api.apify.com/v2/acts/v2sx~shopify-products-scraper/run-sync-get-dataset-items?token=$APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"storeUrls": ["https://www.allbirds.com"], "maxItems": 25}'
```

```python
from apify_client import ApifyClient

client = ApifyClient("YOUR_APIFY_TOKEN")
run = client.actor("v2sx/substack-scraper").call(run_input={
    "mode": "archive",
    "publicationUrls": ["https://www.lennysnewsletter.com"],
    "maxItems": 20,
})
for item in client.dataset(run["defaultDatasetId"]).iterate_items():
    print(item["title"], item["reactionsCount"], item["url"])
```

## Custom Scrapers & UK Lead Pipelines
Need a custom HTTP/JSON scraper, Clay/n8n workflow, or pre-audited UK B2B lead list? Reach out via [github.com/GiorgiBWork](https://github.com/GiorgiBWork).
