import asyncio
import json
import sys
from datetime import datetime, timezone
from typing import Any

import httpx

YC_ALL_URL = "https://yc-oss.github.io/api/companies/all.json"
YC_HIRING_URL = "https://yc-oss.github.io/api/companies/hiring.json"
YC_TOP_URL = "https://yc-oss.github.io/api/companies/top.json"


def normalize_yc(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": c.get("id"),
        "name": c.get("name") or "",
        "slug": c.get("slug") or "",
        "ycUrl": c.get("url") or f"https://www.ycombinator.com/companies/{c.get('slug', '')}",
        "website": c.get("website") or "",
        "oneLiner": c.get("one_liner") or "",
        "longDescription": (c.get("long_description") or "")[:600],
        "batch": c.get("batch") or "",
        "status": c.get("status") or "",
        "industry": c.get("industry") or "",
        "subindustry": c.get("subindustry") or "",
        "industries": c.get("industries") or [],
        "tags": c.get("tags") or [],
        "teamSize": c.get("team_size"),
        "allLocations": c.get("all_locations") or "",
        "regions": c.get("regions") or [],
        "isHiring": bool(c.get("isHiring", False)),
        "topCompany": bool(c.get("top_company", False)),
        "stage": c.get("stage") or "",
        "launchedAt": c.get("launched_at"),
        "scrapedAt": datetime.now(timezone.utc).isoformat(),
    }


async def scrape_yc(
    query: str = "",
    batch: str = "",
    industry: str = "",
    hiring_only: bool = False,
    top_only: bool = False,
    status: str = "",
    max_items: int = 50,
    push_cb=None,
) -> list[dict[str, Any]]:
    url = YC_TOP_URL if top_only else (YC_HIRING_URL if hiring_only else YC_ALL_URL)
    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True, http2=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        companies = resp.json()

    ql = (query or "").strip().lower()
    bl = (batch or "").strip().lower()
    il = (industry or "").strip().lower()
    sl = (status or "").strip().lower()

    results: list[dict[str, Any]] = []
    for c in companies:
        if len(results) >= max_items:
            break
        rec = normalize_yc(c)
        if bl and bl not in rec["batch"].lower():
            continue
        if sl and sl != rec["status"].lower():
            continue
        if il:
            hay_i = " ".join([rec["industry"], rec["subindustry"], *rec["industries"], *rec["tags"]]).lower()
            if il not in hay_i:
                continue
        if ql:
            hay = " ".join([rec["name"], rec["oneLiner"], rec["longDescription"], rec["industry"], *rec["tags"], rec["allLocations"]]).lower()
            if ql not in hay:
                continue
        results.append(rec)
        if push_cb is not None:
            if await push_cb(rec) is False:
                return results
    return results


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await scrape_yc(query="ai", hiring_only=True, max_items=5)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        inp = await Actor.get_input() or {}
        items = await scrape_yc(
            query=inp.get("query") or "",
            batch=inp.get("batch") or "",
            industry=inp.get("industry") or "",
            hiring_only=bool(inp.get("hiringOnly", False)),
            top_only=bool(inp.get("topOnly", False)),
            status=inp.get("status") or "",
            max_items=int(inp.get("maxItems") or 50),
            push_cb=None,
        )
        for item in items:
            await Actor.push_data(item)
            try:
                res = await Actor.charge(event_name="result", count=1)
                if res is not None and getattr(res, "event_charge_limit_reached", False):
                    break
            except Exception as exc:
                Actor.log.debug(f"Charge skipped: {exc}")
        Actor.log.info(f"Extracted {len(items)} Y Combinator companies.")
