# GoodFirms B2B Agency Scraper

Extract structured, outbound-ready B2B agency leads from **GoodFirms.co** in seconds — **zero headless Chrome**, **128–256 MB RAM**, and **no paid proxies required**.

Built for **Clay**, **n8n**, **Make**, **Zapier**, cold email lead lists, and competitive agency intelligence.

## What You Get Per Agency
- **Agency Name** & **Clean Website URL** (all GoodFirms UTM referral params automatically stripped)
- **Verified Badge** (e.g., `Pro Verified`)
- **Star Rating** & **Review Count**
- **Hourly Rate** (e.g., `$50 - $99/hr`), **Team Size** (`10 - 49`), **Founded Year**
- **Location** (city + country) with built-in location filtering
- **AI Tools Stack**, **Key Selling Points**, **Top Verified Client Quote**, & **GoodFirms Profile URL**

## Example Input
```json
{
  "startUrls": [
    { "url": "https://www.goodfirms.co/companies/web-development-agency" }
  ],
  "maxItems": 25,
  "minRating": 4.5,
  "locationFilter": "United Kingdom"
}
```

## Example Output
```json
{
  "agencyName": "Bilberrry",
  "website": "https://bilberrry.com",
  "verifiedBadge": "Pro Verified",
  "rating": 5.0,
  "reviewCount": 15,
  "hourlyRate": "$50 - $99/hr",
  "employees": "10 - 49",
  "foundedYear": "2010",
  "location": "Seattle, United States",
  "aiTools": ["Claude"],
  "highlights": [
    "We build around your business goals",
    "Strategy, design and engineering under one roof"
  ],
  "topReviewQuote": "They've created something that will have a significant impact in our field.",
  "profileUrl": "https://www.goodfirms.co/company/bilberrry",
  "sourceUrl": "https://www.goodfirms.co/companies/web-development-agency"
}
```

## Why Use This Actor Over Browser Scrapers?
- **10x cheaper compute**: runs on 128–256 MB RAM with direct HTTP + lxml parsing (no Chromium).
- **Direct Clay / n8n / Make ready**: clean normalized websites ready for waterfall email enrichment.
- **Pay-Per-Event friendly**: predictable per-record pricing (`result` event).
