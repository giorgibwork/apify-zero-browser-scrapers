import asyncio
import json
import sys
from datetime import datetime, timezone
from typing import Any

import httpx

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json",
}


def _to_float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def normalize_polymarket(m: dict[str, Any]) -> dict[str, Any]:
    prices_raw = m.get("outcomePrices")
    yes_p = no_p = None
    if isinstance(prices_raw, str):
        try:
            arr = json.loads(prices_raw)
            if len(arr) >= 2:
                yes_p = _to_float(arr[0])
                no_p = _to_float(arr[1])
        except Exception:
            pass
    elif isinstance(prices_raw, list) and len(prices_raw) >= 2:
        yes_p = _to_float(prices_raw[0])
        no_p = _to_float(prices_raw[1])
    slug = m.get("slug") or ""
    vol_total = _to_float(m.get("volumeNum") or m.get("volume")) or 0.0
    vol_24h = _to_float(m.get("volume24hr")) or 0.0
    liq = _to_float(m.get("liquidityNum") or m.get("liquidity")) or 0.0
    best_bid = _to_float(m.get("bestBid"))
    best_ask = _to_float(m.get("bestAsk"))
    spread = round(best_ask - best_bid, 4) if (best_bid is not None and best_ask is not None) else None
    return {
        "platform": "polymarket",
        "marketId": str(m.get("id") or ""),
        "ticker": m.get("conditionId") or slug,
        "question": m.get("question") or "",
        "url": f"https://polymarket.com/event/{slug}" if slug else "https://polymarket.com",
        "category": m.get("category") or "",
        "status": "open" if (m.get("active") and not m.get("closed")) else "closed",
        "yesPrice": round(yes_p, 4) if yes_p is not None else None,
        "noPrice": round(no_p, 4) if no_p is not None else None,
        "yesProbPct": round(yes_p * 100.0, 2) if yes_p is not None else None,
        "spread": spread,
        "volumeTotalUsd": round(vol_total, 2),
        "volume24hUsd": round(vol_24h, 2),
        "liquidityUsd": round(liq, 2),
        "openInterest": None,
        "closeTime": m.get("endDate") or "",
        "scrapedAt": datetime.now(timezone.utc).isoformat(),
    }


def normalize_kalshi(m: dict[str, Any]) -> dict[str, Any]:
    ticker = m.get("ticker") or ""
    event_ticker = m.get("event_ticker") or ""
    # Kalshi exposes yes_bid_dollars / yes_ask_dollars or yes_bid (cents)
    yb = _to_float(m.get("yes_bid_dollars"))
    ya = _to_float(m.get("yes_ask_dollars"))
    last_p = _to_float(m.get("last_price_dollars"))
    if yb is None and m.get("yes_bid") is not None:
        yb = (_to_float(m.get("yes_bid")) or 0.0) / 100.0
    if ya is None and m.get("yes_ask") is not None:
        ya = (_to_float(m.get("yes_ask")) or 0.0) / 100.0
    if last_p is None and m.get("last_price") is not None:
        last_p = (_to_float(m.get("last_price")) or 0.0) / 100.0
    yes_p = last_p if (last_p is not None and last_p > 0) else (
        round((yb + ya) / 2.0, 4) if (yb is not None and ya is not None) else yb
    )
    no_p = round(1.0 - yes_p, 4) if yes_p is not None else None
    spread = round(ya - yb, 4) if (yb is not None and ya is not None) else None
    vol_total = _to_float(m.get("volume_fp") or m.get("volume")) or 0.0
    vol_24h = _to_float(m.get("volume_24h_fp") or m.get("volume_24h")) or 0.0
    oi = _to_float(m.get("open_interest_fp") or m.get("open_interest")) or 0.0
    liq = _to_float(m.get("liquidity_dollars")) or 0.0
    return {
        "platform": "kalshi",
        "marketId": ticker,
        "ticker": ticker,
        "question": m.get("title") or m.get("subtitle") or ticker,
        "url": f"https://kalshi.com/markets/{event_ticker.lower()}/{ticker.lower()}" if event_ticker else f"https://kalshi.com/markets/{ticker.lower()}",
        "category": m.get("category") or m.get("market_type") or "",
        "status": m.get("status") or "",
        "yesPrice": round(yes_p, 4) if yes_p is not None else None,
        "noPrice": no_p,
        "yesProbPct": round(yes_p * 100.0, 2) if yes_p is not None else None,
        "spread": spread,
        "volumeTotalUsd": round(vol_total, 2),
        "volume24hUsd": round(vol_24h, 2),
        "liquidityUsd": round(liq, 2),
        "openInterest": round(oi, 2),
        "closeTime": m.get("close_time") or m.get("expiration_time") or "",
        "scrapedAt": datetime.now(timezone.utc).isoformat(),
    }


async def scrape_prediction_markets(
    platforms: list[str] | None = None,
    query: str = "",
    active_only: bool = True,
    min_volume_usd: float = 0.0,
    max_items_per_platform: int = 20,
    push_cb=None,
) -> list[dict[str, Any]]:
    plats = [p.strip().lower() for p in (platforms or ["polymarket", "kalshi"])]
    q_low = (query or "").strip().lower()
    results: list[dict[str, Any]] = []

    async with httpx.AsyncClient(headers=DEFAULT_HEADERS, timeout=20.0, follow_redirects=True, http2=True) as client:
        if "polymarket" in plats:
            got = 0
            offset = 0
            while got < max_items_per_platform and offset < 500:
                params: dict[str, Any] = {"limit": 100, "offset": offset, "order": "volume24hr", "ascending": "false"}
                if active_only:
                    params["active"] = "true"
                    params["closed"] = "false"
                resp = await client.get("https://gamma-api.polymarket.com/markets", params=params)
                if resp.status_code != 200:
                    break
                arr = resp.json()
                if not isinstance(arr, list) or not arr:
                    break
                for m in arr:
                    if got >= max_items_per_platform:
                        break
                    rec = normalize_polymarket(m)
                    if q_low and q_low not in (rec["question"] + " " + rec["category"]).lower():
                        continue
                    if rec["volumeTotalUsd"] < min_volume_usd:
                        continue
                    results.append(rec)
                    got += 1
                    if push_cb is not None:
                        if await push_cb(rec) is False:
                            return results
                if len(arr) < 100:
                    break
                offset += 100

        if "kalshi" in plats:
            got = 0
            cursor = None
            pages = 0
            while got < max_items_per_platform and pages < 8:
                params = {"limit": 100}
                if active_only:
                    params["status"] = "open"
                if cursor:
                    params["cursor"] = cursor
                resp = await client.get("https://api.elections.kalshi.com/trade-api/v2/markets", params=params)
                if resp.status_code != 200:
                    break
                data = resp.json()
                arr = data.get("markets") or []
                if not arr:
                    break
                for m in arr:
                    if got >= max_items_per_platform:
                        break
                    rec = normalize_kalshi(m)
                    if q_low and q_low not in (rec["question"] + " " + rec["ticker"] + " " + rec["category"]).lower():
                        continue
                    if rec["volumeTotalUsd"] < min_volume_usd:
                        continue
                    results.append(rec)
                    got += 1
                    if push_cb is not None:
                        if await push_cb(rec) is False:
                            return results
                cursor = data.get("cursor")
                if not cursor:
                    break
                pages += 1
    return results


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await scrape_prediction_markets(max_items_per_platform=3)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        inp = await Actor.get_input() or {}
        platforms = inp.get("platforms") or ["polymarket", "kalshi"]
        query = inp.get("query") or ""
        active_only = bool(inp.get("activeOnly", True))
        min_vol = float(inp.get("minVolumeUsd") or 0.0)
        max_per = int(inp.get("maxItemsPerPlatform") or 20)

        async def push_and_charge(item: dict[str, Any]) -> bool:
            await Actor.push_data(item)
            try:
                res = await Actor.charge(event_name="result", count=1)
                if res is not None and getattr(res, "event_charge_limit_reached", False):
                    return False
            except Exception as exc:
                Actor.log.debug(f"Charge skipped: {exc}")
            return True

        items = await scrape_prediction_markets(
            platforms=platforms,
            query=query,
            active_only=active_only,
            min_volume_usd=min_vol,
            max_items_per_platform=max_per,
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Extracted {len(items)} live prediction markets.")
