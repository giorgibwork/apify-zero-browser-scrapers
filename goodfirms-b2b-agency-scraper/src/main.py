import asyncio
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from typing import Any

BASE_URL = "https://www.goodfirms.co"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def clean_website(url: str | None) -> str:
    if not url:
        return ""
    url = html.unescape(url).strip()
    parsed = urllib.parse.urlsplit(url)
    if not parsed.scheme:
        return url
    qs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_")
    ]
    clean_q = urllib.parse.urlencode(qs)
    path = parsed.path.rstrip("/") if parsed.path == "/" else parsed.path
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, clean_q, ""))


def strip_tags(raw: str) -> str:
    text = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def parse_goodfirms_html(page_html: str, source_url: str) -> list[dict[str, Any]]:
    try:
        from bs4 import BeautifulSoup
        return _parse_with_bs4(page_html, source_url, BeautifulSoup)
    except ImportError:
        return _parse_with_regex(page_html, source_url)


def _parse_with_bs4(page_html: str, source_url: str, BeautifulSoup: Any) -> list[dict[str, Any]]:
    soup = BeautifulSoup(page_html, "lxml")
    items: list[dict[str, Any]] = []
    for li in soup.select("li.firm-wrapper"):
        name_el = li.select_one("h3.firm-name a, h3.firm-name")
        agency_name = (li.get("entity-name") or (name_el.get_text(" ", strip=True) if name_el else "")).strip()
        if not agency_name:
            continue

        web_a = li.select_one("a.visit-website")
        website = clean_website(web_a.get("href")) if web_a else ""

        prof_a = li.select_one("a.profile-link, a.visit-profile")
        prof_href = prof_a.get("href", "") if prof_a else ""
        if prof_href:
            prof_href = urllib.parse.urljoin(BASE_URL, prof_href.split("#")[0])

        badge_el = li.select_one(".firm-badge")
        verified_badge = badge_el.get_text(" ", strip=True) if badge_el else ""

        rating = None
        rating_el = li.select_one(".rating-number")
        if rating_el:
            try:
                rating = float(rating_el.get_text(strip=True))
            except ValueError:
                rating = None

        review_count = 0
        rev_el = li.select_one(".firm-rating a.visit-profile")
        if rev_el:
            m = re.search(r"(\d+)", rev_el.get_text(" ", strip=True).replace(",", ""))
            if m:
                review_count = int(m.group(1))

        def pick_span(sel: str) -> str:
            el = li.select_one(f"{sel} span")
            return el.get_text(" ", strip=True) if el else ""

        hourly_rate = pick_span(".firm-pricing")
        employees = pick_span(".firm-employees")
        founded_year = pick_span(".firm-founded")
        location = pick_span(".firm-location")

        ai_tools = [el.get_text(" ", strip=True) for el in li.select(".aitool-box-title") if el.get_text(strip=True)]
        highlights = [el.get_text(" ", strip=True) for el in li.select(".firm-why-choice li") if el.get_text(strip=True)]

        quote_el = li.select_one(".verified-top-review q")
        top_review_quote = quote_el.get_text(" ", strip=True) if quote_el else ""

        desc_el = li.select_one("p.firm-short-description")
        description = ""
        if desc_el:
            for a in desc_el.select("a.profile-link"):
                a.decompose()
            description = re.sub(r"\s+", " ", desc_el.get_text(" ", strip=True)).strip(" .")

        items.append({
            "agencyName": agency_name,
            "website": website,
            "verifiedBadge": verified_badge,
            "rating": rating,
            "reviewCount": review_count,
            "hourlyRate": hourly_rate,
            "employees": employees,
            "foundedYear": founded_year,
            "location": location,
            "aiTools": ai_tools,
            "highlights": highlights,
            "topReviewQuote": top_review_quote,
            "description": description,
            "profileUrl": prof_href,
            "sourceUrl": source_url,
        })
    return items


def _parse_with_regex(page_html: str, source_url: str) -> list[dict[str, Any]]:
    chunks = re.split(r'(?=<li class="firm-wrapper")', page_html)
    items: list[dict[str, Any]] = []
    for chunk in chunks[1:]:
        card = chunk[:10000]
        m_name = re.search(r'entity-name="([^"]+)"', card)
        if not m_name:
            continue
        agency_name = html.unescape(m_name.group(1)).strip()
        m_web = re.search(r'<a[^>]+href="([^"]+)"[^>]*class="[^"]*visit-website[^"]*"', card)
        website = clean_website(m_web.group(1)) if m_web else ""
        m_prof = re.search(r'href="(/company/[^"#]+)', card)
        profile_url = urllib.parse.urljoin(BASE_URL, m_prof.group(1)) if m_prof else ""
        m_badge = re.search(r'class="firm-badge[^"]*"[^>]*>(.*?)</span>\s*</div>', card, re.S)
        badge = strip_tags(m_badge.group(1)) if m_badge else ""
        m_rat = re.search(r'class="rating-number">([0-9.]+)<', card)
        rating = float(m_rat.group(1)) if m_rat else None
        m_rev = re.search(r'class="visit-profile"[^>]*>\s*(\d+)', card)
        review_count = int(m_rev.group(1)) if m_rev else 0

        def rx_span(cls: str) -> str:
            m = re.search(rf'class="{cls}[^"]*"[^>]*>.*?<span>(.*?)</span>', card, re.S)
            return strip_tags(m.group(1)) if m else ""

        ai_tools = [strip_tags(x) for x in re.findall(r'class="aitool-box-title">(.*?)</span>', card, re.S)]
        m_q = re.search(r'<q>(.*?)</q>', card, re.S)
        top_quote = strip_tags(m_q.group(1)) if m_q else ""
        m_desc = re.search(r'<p class="firm-short-description">(.*?)</p>', card, re.S)
        desc = re.sub(r"read .*? reviews & insights", "", strip_tags(m_desc.group(1)) if m_desc else "", flags=re.I).strip(" .")

        items.append({
            "agencyName": agency_name,
            "website": website,
            "verifiedBadge": badge,
            "rating": rating,
            "reviewCount": review_count,
            "hourlyRate": rx_span("firm-pricing"),
            "employees": rx_span("firm-employees"),
            "foundedYear": rx_span("firm-founded"),
            "location": rx_span("firm-location"),
            "aiTools": ai_tools,
            "highlights": [],
            "topReviewQuote": top_quote,
            "description": desc,
            "profileUrl": profile_url,
            "sourceUrl": source_url,
        })
    return items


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
    min_rating: float = 0.0,
    location_filter: str = "",
    proxy_url: str | None = None,
    push_cb: Any = None,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    seen: set[str] = set()
    loc_sub = location_filter.strip().lower()

    for base_url in start_urls:
        page = 1
        while len(collected) < max_items and page <= 30:
            page_url = with_page(base_url, page)
            page_html = await fetch_html(page_url, proxy_url=proxy_url)
            cards = parse_goodfirms_html(page_html, page_url)
            if not cards:
                break

            batch: list[dict[str, Any]] = []
            new_on_page = 0
            for item in cards:
                key = (item.get("profileUrl") or item.get("agencyName") or "").lower()
                if not key or key in seen:
                    continue
                seen.add(key)
                new_on_page += 1
                if min_rating > 0 and (item["rating"] is None or item["rating"] < min_rating):
                    continue
                if loc_sub and loc_sub not in (item.get("location") or "").lower():
                    continue
                batch.append(item)
                collected.append(item)
                if len(collected) >= max_items:
                    break

            if batch and push_cb is not None:
                cont = await push_cb(batch)
                if not cont:
                    return collected
            if new_on_page == 0:
                break
            page += 1
    return collected


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await run_scrape(["https://www.goodfirms.co/companies/web-development-agency"], max_items=5)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        raw_urls = actor_input.get("startUrls") or [{"url": "https://www.goodfirms.co/companies/web-development-agency"}]
        start_urls = [u["url"] if isinstance(u, dict) else str(u) for u in raw_urls if u]
        max_items = int(actor_input.get("maxItems") or 5)
        min_rating = float(actor_input.get("minRating") or 0)
        location_filter = str(actor_input.get("locationFilter") or "")

        proxy_url = None
        proxy_cfg_in = actor_input.get("proxyConfiguration")
        if isinstance(proxy_cfg_in, dict) and (proxy_cfg_in.get("useApifyProxy") or proxy_cfg_in.get("proxyUrls")):
            proxy_cfg = await Actor.create_proxy_configuration(actor_proxy_input=proxy_cfg_in)
            if proxy_cfg:
                proxy_url = await proxy_cfg.new_url()

        Actor.log.info(f"Starting GoodFirms scrape: urls={len(start_urls)} maxItems={max_items}")

        async def push_and_charge(batch: list[dict[str, Any]]) -> bool:
            await Actor.push_data(batch)
            return await safe_charge(Actor, len(batch))

        items = await run_scrape(
            start_urls=start_urls,
            max_items=max_items,
            min_rating=min_rating,
            location_filter=location_filter,
            proxy_url=proxy_url,
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Finished GoodFirms scrape: extracted {len(items)} agencies.")
