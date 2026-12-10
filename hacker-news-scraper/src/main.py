import asyncio
import html
import json
import re
import sys
from datetime import datetime, timezone
from typing import Any

import httpx

ALGOLIA_SEARCH = "https://hn.algolia.com/api/v1/search"
ALGOLIA_BY_DATE = "https://hn.algolia.com/api/v1/search_by_date"


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(raw))).strip()


def normalize_hit(h: dict[str, Any]) -> dict[str, Any]:
    oid = str(h.get("objectID") or "")
    return {
        "objectId": oid,
        "hnUrl": f"https://news.ycombinator.com/item?id={oid}" if oid else "",
        "title": h.get("title") or h.get("story_title") or "",
        "url": h.get("url") or h.get("story_url") or "",
        "author": h.get("author") or "",
        "points": h.get("points") or 0,
        "numComments": h.get("num_comments") or 0,
        "createdAt": h.get("created_at") or "",
        "tags": h.get("_tags") or [],
        "text": _strip_html(h.get("story_text") or h.get("comment_text") or "")[:1200],
        "storyId": h.get("story_id"),
        "scrapedAt": datetime.now(timezone.utc).isoformat(),
    }


async def scrape_hn(
    query: str = "AI agent",
    tags: str = "story",
    sort_by: str = "date",
    min_points: int = 0,
    max_items: int = 30,
    push_cb=None,
) -> list[dict[str, Any]]:
    endpoint = ALGOLIA_BY_DATE if sort_by == "date" else ALGOLIA_SEARCH
    results: list[dict[str, Any]] = []
    page = 0
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, http2=True) as client:
        while len(results) < max_items and page < 20:
            params: dict[str, Any] = {
                "query": query,
                "hitsPerPage": min(100, max(20, max_items - len(results))),
                "page": page,
            }
            if tags:
                params["tags"] = tags
            if min_points > 0:
                params["numericFilters"] = f"points>={min_points}"
            resp = await client.get(endpoint, params=params)
            if resp.status_code != 200:
                break
            data = resp.json()
            hits = data.get("hits") or []
            if not hits:
                break
            for h in hits:
                if len(results) >= max_items:
                    break
                rec = normalize_hit(h)
                results.append(rec)
                if push_cb is not None:
                    if await push_cb(rec) is False:
                        return results
            if page + 1 >= int(data.get("nbPages") or 1):
                break
            page += 1
    return results


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await scrape_hn(query="AI", tags="show_hn", sort_by="date", max_items=5)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        inp = await Actor.get_input() or {}
        async def push_and_charge(item: dict[str, Any]) -> bool:
            await Actor.push_data(item)
            try:
                res = await Actor.charge(event_name="result", count=1)
                if res is not None and getattr(res, "event_charge_limit_reached", False):
                    return False
            except Exception as exc:
                Actor.log.debug(f"Charge skipped: {exc}")
            return True

        items = await scrape_hn(
            query=inp.get("query") or "AI",
            tags=inp.get("tags") or "story",
            sort_by=(inp.get("sortBy") or "date").strip().lower(),
            min_points=int(inp.get("minPoints") or 0),
            max_items=int(inp.get("maxItems") or 30),
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Extracted {len(items)} Hacker News items.")
