import asyncio
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
}


def clean_text(raw: Any) -> str:
    if not raw:
        return ""
    text = html.unescape(str(raw))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def to_int(val: Any) -> int:
    try:
        return int(float(str(val).replace(" ", "").strip()))
    except (TypeError, ValueError):
        return 0


def parse_kwork_html(page_html: str, source_url: str) -> tuple[list[dict[str, Any]], int]:
    m = re.search(r"window\.stateData\s*=\s*", page_html)
    if not m:
        return [], 1

    decoder = json.JSONDecoder()
    state_data, _ = decoder.raw_decode(page_html[m.end():])
    pag = state_data.get("wantsListData", {}).get("pagination", {})
    wants = pag.get("data") or []
    last_page = to_int(pag.get("last_page") or 1) or 1

    parsed = urllib.parse.urlsplit(source_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    items: list[dict[str, Any]] = []
    for w in wants:
        pid = to_int(w.get("id"))
        if not pid:
            continue
        user = w.get("user") or {}
        hint = w.get("altStatusHint") or {}
        budget = to_int(w.get("priceLimit"))
        max_budget = to_int(w.get("possiblePriceLimit")) or budget
        files = w.get("files") or []

        items.append({
            "projectId": pid,
            "title": clean_text(w.get("name")),
            "description": clean_text(w.get("description")),
            "budgetRub": budget,
            "maxBudgetRub": max_budget,
            "proposalsCount": to_int(w.get("kwork_count")),
            "viewsCount": to_int(w.get("views_dirty")),
            "status": clean_text(hint.get("title") or w.get("status")),
            "timeLeft": clean_text(w.get("timeLeft")),
            "categoryId": str(w.get("category_id") or ""),
            "createdAt": str(w.get("date_create") or ""),
            "expiresAt": str(w.get("date_expire") or ""),
            "buyerUsername": str(user.get("username") or ""),
            "buyerProfileUrl": str(w.get("wantUserGetProfileUrl") or ""),
            "buyerCompletedOrders": to_int(w.get("orderManagerStatusDone")),
            "attachmentsCount": len(files) if isinstance(files, list) else 0,
            "projectUrl": f"{origin}/projects/{pid}",
            "sourceUrl": source_url,
        })
    return items, last_page


def with_page(url: str, page: int) -> str:
    if page <= 1:
        return url
    parts = urllib.parse.urlsplit(url)
    qs = dict(urllib.parse.parse_qsl(parts.query))
    qs["page"] = str(page)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(qs), ""))


async def fetch_html(url: str, proxy_url: str | None = None) -> str:
    try:
        import httpx
        kwargs: dict[str, Any] = {"headers": DEFAULT_HEADERS, "timeout": 25.0, "follow_redirects": True}
        if proxy_url:
            kwargs["proxy"] = proxy_url
        async with httpx.AsyncClient(**kwargs) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.text
    except ImportError:
        req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8", errors="ignore")


async def safe_charge(actor_cls: Any, count: int) -> bool:
    charge_fn = getattr(actor_cls, "charge", None)
    if charge_fn is None or count <= 0:
        return True
    try:
        res = await charge_fn(event_name="result", count=count)
        if res is not None and getattr(res, "event_charge_limit_reached", False):
            return False
    except Exception as exc:
        actor_cls.log.debug(f"Charge skipped: {exc}")
    return True


async def run_scrape(
    start_urls: list[str],
    max_items: int = 5,
    min_budget_rub: int = 0,
    keyword: str = "",
    proxy_url: str | None = None,
    push_cb: Any = None,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    seen: set[int] = set()
    kw = keyword.strip().lower()

    for base_url in start_urls:
        page = 1
        last_page = 1
        while len(collected) < max_items and page <= last_page and page <= 25:
            page_url = with_page(base_url, page)
            page_html = await fetch_html(page_url, proxy_url=proxy_url)
            projects, last_page = parse_kwork_html(page_html, page_url)
            if not projects:
                break

            batch: list[dict[str, Any]] = []
            for p in projects:
                pid = p["projectId"]
                if pid in seen:
                    continue
                seen.add(pid)
                if min_budget_rub > 0 and p["maxBudgetRub"] < min_budget_rub:
                    continue
                if kw and kw not in (p["title"] + " " + p["description"]).lower():
                    continue
                batch.append(p)
                collected.append(p)
                if len(collected) >= max_items:
                    break

            if batch and push_cb is not None:
                cont = await push_cb(batch)
                if not cont:
                    return collected
            page += 1
    return collected


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await run_scrape(["https://kwork.ru/projects?c=41"], max_items=5)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        raw_urls = actor_input.get("startUrls") or [{"url": "https://kwork.ru/projects?c=41"}]
        start_urls = [u["url"] if isinstance(u, dict) else str(u) for u in raw_urls if u]
        max_items = int(actor_input.get("maxItems") or 5)
        min_budget_rub = int(actor_input.get("minBudgetRub") or 0)
        keyword = str(actor_input.get("keyword") or "")

        proxy_url = None
        proxy_cfg_in = actor_input.get("proxyConfiguration")
        if isinstance(proxy_cfg_in, dict) and (proxy_cfg_in.get("useApifyProxy") or proxy_cfg_in.get("proxyUrls")):
            proxy_cfg = await Actor.create_proxy_configuration(actor_proxy_input=proxy_cfg_in)
            if proxy_cfg:
                proxy_url = await proxy_cfg.new_url()

        Actor.log.info(f"Starting Kwork.ru scrape: urls={len(start_urls)} maxItems={max_items}")

        async def push_and_charge(batch: list[dict[str, Any]]) -> bool:
            await Actor.push_data(batch)
            return await safe_charge(Actor, len(batch))

        items = await run_scrape(
            start_urls=start_urls,
            max_items=max_items,
            min_budget_rub=min_budget_rub,
            keyword=keyword,
            proxy_url=proxy_url,
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Finished Kwork.ru scrape: extracted {len(items)} projects.")
