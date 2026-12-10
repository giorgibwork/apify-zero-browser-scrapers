# Kwork.ru Projects & Budgets Scraper (RU / EN)

Extract live buyer projects, budgets in RUB, proposal counts, buyer history, and full UTF-8 Russian descriptions from **Kwork.ru** (and **Kwork.com**) — **zero headless browser**, **128–256 MB RAM**, and **no login or paid proxies required**.

Built for **n8n / Make / Telegram instant job-alert bots**, agencies hunting fresh CIS freelance budgets, and Russian B2B demand analytics.

## Extracted Fields
- `projectId`, `title`, `description` (clean Russian UTF-8)
- `budgetRub` (target budget) & `maxBudgetRub` (acceptable upper budget)
- `proposalsCount` (current bids), `viewsCount`, `timeLeft`, `status`
- `buyerUsername`, `buyerProfileUrl`, `buyerCompletedOrders`
- `categoryId`, `createdAt`, `expiresAt`, `attachmentsCount`, `projectUrl`

## Example Input
```json
{
  "startUrls": [
    { "url": "https://kwork.ru/projects?c=41" }
  ],
  "maxItems": 20,
  "minBudgetRub": 3000,
  "keyword": "парсер"
}
```

## Popular Kwork.ru Category URLs
- `https://kwork.ru/projects?c=41` — Scripts, Bots & Parsing (Скрипты и боты)
- `https://kwork.ru/projects?c=11` — Web Development & IT (Разработка и IT)
- `https://kwork.ru/projects?c=15` — Design (Дизайн)
- `https://kwork.ru/projects?c=45` — SEO & Traffic (SEO и трафик)
- `https://kwork.ru/projects` — All categories live feed

## Pay-Per-Event Ready
Charges only for real delivered projects via the `result` event, with ultra-low compute overhead (<5s typical run on 256 MB RAM).
