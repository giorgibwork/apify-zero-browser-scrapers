# Polymarket & Kalshi Live Odds Scraper

Unified zero-browser prediction markets scraper combining **Polymarket** (`gamma-api.polymarket.com`) and **Kalshi** (`api.elections.kalshi.com`) into one normalized schema.

## What it extracts
- `platform` (`polymarket` / `kalshi`), `marketId`, `ticker`, `question`, `url`
- `yesPrice`, `noPrice`, `yesProbPct`, `spread`
- `volume24hUsd`, `volumeTotalUsd`, `liquidityUsd`, `openInterest`, `closeTime`

## Why this Actor
- Official public REST APIs — zero browser overhead, zero proxy required, `<4s` default runs at `256 MB` RAM.
- Ideal for cross-exchange probability tracking, arbitrage monitors, dashboards, n8n, and AI agents.
