# Shopify Products & Pricing Scraper (Fast HTTP)

Extract structured product catalogs, SKUs, variant pricing, compare-at discounts, stock status, images, and tags from **any Shopify store** without launching a browser.

## Why this Actor
- **10x faster & cheaper:** Pure HTTP/2 JSON extraction (`256 MB` RAM) — finishes 25 products in ~2 seconds.
- **Zero proxy required:** Reads Shopify's native public `/products.json` and `/collections/{handle}/products.json` endpoints cleanly.
- **Price & discount intelligence:** Automatically computes `priceMin`, `priceMax`, `compareAtPriceMin`, `discountPercent`, `inStock`, and flattened `skus`.
- **Automation-ready:** Clean JSON/CSV output for competitor price tracking, Clay, n8n, Make, and AI agents.
