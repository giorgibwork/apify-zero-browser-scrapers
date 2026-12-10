import asyncio
import json
import sys
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from curl_cffi.requests import AsyncSession


def _norm_pub(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = f"https://{u}.substack.com" if "." not in u else "https://" + u
    p = urlparse(u)
    return f"{p.scheme}://{p.netloc}".rstrip("/")


def flatten_post(pub_base: str, post: dict[str, Any]) -> dict[str, Any]:
    bylines = post.get("publishedBylines") or []
    author = bylines[0] if bylines else {}
    return {
        "recordType": "post",
        "publication": urlparse(pub_base).netloc,
        "postId": post.get("id"),
        "title": post.get("title") or "",
        "subtitle": post.get("subtitle") or "",
        "slug": post.get("slug") or "",
        "url": post.get("canonical_url") or f"{pub_base}/p/{post.get('slug', '')}",
        "postDate": post.get("post_date") or "",
        "audience": post.get("audience") or "",
        "type": post.get("type") or "",
        "wordCount": post.get("wordcount") or 0,
        "reactionsCount": post.get("reaction_count") or 0,
        "commentsCount": post.get("comment_count") or 0,
        "restacksCount": post.get("restacks") or 0,
        "authorName": author.get("name") or "",
        "authorHandle": author.get("handle") or "",
        "coverImage": post.get("cover_image") or "",
        "truncatedBodyText": (post.get("truncated_body_text") or post.get("description") or "")[:600],
        "scrapedAt": datetime.now(timezone.utc).isoformat(),
    }


def flatten_publication(pub: dict[str, Any]) -> dict[str, Any]:
    sub = pub.get("subdomain") or ""
    custom = pub.get("custom_domain") or ""
    url = f"https://{custom}" if custom else (f"https://{sub}.substack.com" if sub else "")
    return {
        "recordType": "publication",
        "publicationId": pub.get("id"),
        "name": pub.get("name") or "",
        "subdomain": sub,
        "customDomain": custom,
        "url": url,
        "authorName": pub.get("author_name") or "",
        "authorHandle": pub.get("author_handle") or "",
        "description": (pub.get("hero_text") or pub.get("copyright") or "")[:500],
        "freeSubscriberCount": pub.get("free_subscriber_count") or pub.get("rankingDetailFreeIncluded") or "",
        "rankingDetail": pub.get("rankingDetail") or "",
        "language": pub.get("language") or "",
        "explicit": bool(pub.get("explicit", False)),
        "scrapedAt": datetime.now(timezone.utc).isoformat(),
    }


async def scrape_substack(
    mode: str = "archive",
    publication_urls: list[str] | None = None,
    search_query: str = "",
    sort: str = "new",
    max_items: int = 20,
    proxy_url: str | None = None,
    push_cb=None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    sess_kwargs: dict[str, Any] = {"impersonate": "chrome131", "timeout": 20.0}
    if proxy_url:
        sess_kwargs["proxies"] = {"http": proxy_url, "https": proxy_url}

    async with AsyncSession(**sess_kwargs) as client:
        if mode == "search" or (search_query and not publication_urls):
            q = (search_query or "ai").strip()
            offset = 0
            while len(results) < max_items:
                limit = min(20, max_items - len(results))
                resp = await client.get(
                    "https://substack.com/api/v1/publication/search",
                    params={"query": q, "limit": limit, "offset": offset},
                )
                if resp.status_code != 200:
                    break
                data = resp.json()
                pubs = data.get("results") or []
                if not pubs:
                    break
                for pub in pubs:
                    if len(results) >= max_items:
                        break
                    item = flatten_publication(pub)
                    results.append(item)
                    if push_cb is not None:
                        if await push_cb(item) is False:
                            return results
                if len(pubs) < limit:
                    break
                offset += len(pubs)
        else:
            pubs = publication_urls or ["https://www.lennysnewsletter.com"]
            for raw_pub in pubs:
                if len(results) >= max_items:
                    break
                base = _norm_pub(raw_pub)
                if not base:
                    continue
                cursor = None
                while len(results) < max_items:
                    limit = min(20, max_items - len(results))
                    params: dict[str, Any] = {"sort": sort, "limit": limit}
                    if cursor:
                        params["cursor"] = cursor
                    resp = await client.get(f"{base}/api/v1/archive", params=params)
                    if resp.status_code != 200:
                        break
                    data = resp.json()
                    posts = data if isinstance(data, list) else (data.get("posts") or [])
                    if not posts:
                        break
                    for post in posts:
                        if len(results) >= max_items:
                            break
                        item = flatten_post(base, post)
                        results.append(item)
                        if push_cb is not None:
                            if await push_cb(item) is False:
                                return results
                    cursor = data.get("nextCursor") if isinstance(data, dict) else None
                    if not cursor or len(posts) < limit:
                        break
    return results


async def main() -> None:
    if "--local-test" in sys.argv:
        a = await scrape_substack(mode="archive", publication_urls=["https://www.lennysnewsletter.com"], max_items=3)
        s = await scrape_substack(mode="search", search_query="ai", max_items=3)
        print(json.dumps({"archive": a, "search": s}, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        inp = await Actor.get_input() or {}
        mode = (inp.get("mode") or "archive").strip().lower()
        pub_urls = inp.get("publicationUrls") or ["https://www.lennysnewsletter.com"]
        if isinstance(pub_urls, str):
            pub_urls = [pub_urls]
        search_query = inp.get("searchQuery") or ""
        sort = (inp.get("sort") or "new").strip().lower()
        max_items = int(inp.get("maxItems") or 20)

        proxy_url = None
        pc = inp.get("proxyConfiguration")
        if isinstance(pc, dict) and (pc.get("useApifyProxy") or pc.get("proxyUrls")):
            cfg = await Actor.create_proxy_configuration(actor_proxy_input=pc)
            if cfg:
                proxy_url = await cfg.new_url()

        async def push_and_charge(item: dict[str, Any]) -> bool:
            await Actor.push_data(item)
            try:
                res = await Actor.charge(event_name="result", count=1)
                if res is not None and getattr(res, "event_charge_limit_reached", False):
                    return False
            except Exception as exc:
                Actor.log.debug(f"Charge skipped: {exc}")
            return True

        items = await scrape_substack(
            mode=mode,
            publication_urls=pub_urls,
            search_query=search_query,
            sort=sort,
            max_items=max_items,
            proxy_url=proxy_url,
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Extracted {len(items)} Substack records (mode={mode}).")
