import asyncio
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

BASE_URL = "https://find-and-update.company-information.service.gov.uk"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}
_COMPANY_NO_RE = re.compile(r"^[A-Z0-9]{6,8}$")


def _clean(text: Any) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", html.unescape(str(text))).strip()


def _strip_tags(raw: str) -> str:
    text = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return _clean(text)


def _company_number_from_href(href: str) -> str:
    href = (href or "").strip()
    if "{{" in href or "{{{" in href:
        return ""
    path = urllib.parse.urlsplit(href).path
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2 and parts[0] == "company" and _COMPANY_NO_RE.match(parts[1].upper()):
        return parts[1].upper()
    return ""


def search_url(query: str, page: int = 1) -> str:
    qs = urllib.parse.urlencode({"q": query, "page": page})
    return f"{BASE_URL}/search/companies?{qs}"


build_search_url = search_url


# --------------------------------------------------------------------------- #
# Search page parsing
# --------------------------------------------------------------------------- #

def parse_search_html(page_html: str) -> list[dict[str, Any]]:
    """Parse search results. Skips the Mustache template <li> placeholder
    (href='{{url}}', title '{{{title}}}') and keeps only real results."""
    try:
        from bs4 import BeautifulSoup

        return _parse_search_bs4(page_html, BeautifulSoup)
    except ImportError:
        return _parse_search_regex(page_html)


def _parse_search_bs4(page_html: str, BeautifulSoup: Any) -> list[dict[str, Any]]:
    soup = BeautifulSoup(page_html, "lxml")
    items: list[dict[str, Any]] = []
    for li in soup.select("li.type-company"):
        raw = str(li)
        if "{{url}}" in raw or "{{{title}}}" in raw or "{{{" in raw:
            continue
        a = li.select_one("a[href]")
        if a is None:
            continue
        href = a.get("href", "") or ""
        number = _company_number_from_href(href)
        if not number:
            continue
        name = _clean(a.get_text(" ", strip=True))
        if not name or "{{" in name:
            continue
        incorporated = ""
        address = ""
        for p in li.find_all("p"):
            text = _clean(p.get_text(" ", strip=True))
            if not text:
                continue
            if "incorporated on" in text.lower():
                m = re.search(r"[Ii]ncorporated on\s+(.+)$", text)
                incorporated = m.group(1).strip() if m else ""
            elif "dissolved on" in text.lower():
                m = re.search(r"[Dd]issolved on\s+(.+)$", text)
                incorporated = m.group(1).strip() if m else ""
            elif "meta" in " ".join(p.get("class", [])):
                continue
            elif text:
                address = text
        items.append({
            "companyName": name,
            "companyNumber": number,
            "incorporatedOn": incorporated,
            "registeredAddress": address,
            "profileUrl": f"{BASE_URL}/company/{number}",
        })
    return items


def _parse_search_regex(page_html: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for chunk in re.split(r'(?=<li class="type-company">)', page_html)[1:]:
        chunk = chunk[:6000]
        if "{{url}}" in chunk or "{{{title}}}" in chunk or "{{{" in chunk:
            # Mustache template placeholder is the first <li>; it also
            # contains the following real items, so only skip up to </li>.
            chunk = chunk.split("</li>", 1)[1] if "</li>" in chunk else ""
            if not chunk:
                continue
        m = re.search(r'href="(/company/[A-Z0-9]+)"', chunk)
        if not m:
            continue
        number = _company_number_from_href(m.group(1))
        if not number:
            continue
        m_name = re.search(r'href="/company/[^"]+"[^>]*>(.*?)</a>', chunk, re.S)
        name = _strip_tags(m_name.group(1)) if m_name else ""
        if not name or "{{" in name:
            continue
        m_meta = re.search(r'class="meta crumbtrail"[^>]*>(.*?)</p>', chunk, re.S)
        meta = _strip_tags(m_meta.group(1)) if m_meta else ""
        m_inc = re.search(r"[Ii]ncorporated on\s+(.+)$", meta)
        incorporated = m_inc.group(1).strip() if m_inc else ""
        m_addr = re.search(r"</p>\s*<p>(.*?)</p>", chunk, re.S)
        address = _strip_tags(m_addr.group(1)) if m_addr else ""
        items.append({
            "companyName": name,
            "companyNumber": number,
            "incorporatedOn": incorporated,
            "registeredAddress": address,
            "profileUrl": f"{BASE_URL}/company/{number}",
        })
    return items


# --------------------------------------------------------------------------- #
# Company overview parsing
# --------------------------------------------------------------------------- #

def parse_company_overview_html(page_html: str, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        from bs4 import BeautifulSoup

        return _parse_overview_bs4(page_html, fallback or {}, BeautifulSoup)
    except ImportError:
        return _parse_overview_regex(page_html, fallback or {})


def _text_by_id(soup: Any, el_id: str) -> str:
    el = soup.find(id=el_id)
    return _clean(el.get_text(" ", strip=True)) if el else ""


def _parse_overview_bs4(page_html: str, fallback: dict[str, Any], BeautifulSoup: Any) -> dict[str, Any]:
    soup = BeautifulSoup(page_html, "lxml")
    h1 = soup.find("h1")
    name = _clean(h1.get_text(" ", strip=True)) if h1 else (fallback.get("companyName") or "")
    status = _text_by_id(soup, "company-status")
    ctype = _text_by_id(soup, "company-type-value") or _text_by_id(soup, "company-type")
    incorporated = _text_by_id(soup, "company-creation-date") or (fallback.get("incorporatedOn") or "")
    address = _text_by_id(soup, "roa-address") or (fallback.get("registeredAddress") or "")
    sic: list[str] = []
    for el in soup.select("span[id^='sic']"):
        t = _clean(el.get_text(" ", strip=True))
        if t and t not in sic:
            sic.append(t)
    return {
        "companyName": name or (fallback.get("companyName") or ""),
        "companyNumber": fallback.get("companyNumber") or "",
        "companyStatus": status,
        "companyType": ctype,
        "incorporatedOn": incorporated,
        "registeredAddress": address,
        "sicCodes": ", ".join(sic),
    }


def _parse_overview_regex(page_html: str, fallback: dict[str, Any]) -> dict[str, Any]:
    def by_id(el_id: str) -> str:
        m = re.search(rf'id="{el_id}"[^>]*>(.*?)</(?:span|dd)>', page_html, re.S)
        return _strip_tags(m.group(1)) if m else ""

    m_h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page_html, re.S)
    name = _strip_tags(m_h1.group(1)) if m_h1 else (fallback.get("companyName") or "")
    sic = [
        _strip_tags(x)
        for x in re.findall(r'<span id="sic\d+"[^>]*>(.*?)</span>', page_html, re.S)
    ]
    return {
        "companyName": name or (fallback.get("companyName") or ""),
        "companyNumber": fallback.get("companyNumber") or "",
        "companyStatus": by_id("company-status"),
        "companyType": by_id("company-type-value") or by_id("company-type"),
        "incorporatedOn": by_id("company-creation-date") or (fallback.get("incorporatedOn") or ""),
        "registeredAddress": by_id("roa-address") or (fallback.get("registeredAddress") or ""),
        "sicCodes": ", ".join(dict.fromkeys(s for s in sic if s)),
    }


parse_company_html = parse_company_overview_html


# --------------------------------------------------------------------------- #
# Officers parsing
# --------------------------------------------------------------------------- #

def _active_directors(officers: list[dict[str, str]]) -> tuple[str, int]:
    active = [o for o in officers if o.get("isActive")]
    directors = [o["name"] for o in active if "director" in (o.get("role") or "").lower()]
    names = directors or [o["name"] for o in active]
    return ", ".join(names[:5]), len(officers)


def parse_officers_html(page_html: str) -> tuple[str, int]:
    """Return (activeDirectors comma-string up to 5, officerCount total listed)."""
    try:
        from bs4 import BeautifulSoup

        officers = _parse_officers_bs4(page_html, BeautifulSoup)
    except ImportError:
        officers = _parse_officers_regex(page_html)
    return _active_directors(officers)


def _parse_officers_bs4(page_html: str, BeautifulSoup: Any) -> list[dict[str, str]]:
    soup = BeautifulSoup(page_html, "lxml")
    officers: list[dict[str, str]] = []
    for span in soup.select("span[id^='officer-name-']"):
        a = span.find("a") or span
        name = _clean(a.get_text(" ", strip=True))
        if not name:
            continue
        idx = span.get("id", "").rsplit("-", 1)[-1]
        role = _text_by_id(soup, f"officer-role-{idx}")
        status = _text_by_id(soup, f"officer-status-tag-{idx}")
        is_active = "resign" not in status.lower()
        officers.append({"name": name, "role": role, "status": status, "isActive": is_active})
    return officers


def _parse_officers_regex(page_html: str) -> list[dict[str, str]]:
    names: dict[str, str] = {}
    for idx, raw in re.findall(r'id="officer-name-(\d+)"[^>]*>\s*<a[^>]*>(.*?)</a>', page_html, re.S):
        names[idx] = _strip_tags(raw)
    roles = {
        idx: _strip_tags(raw)
        for idx, raw in re.findall(r'id="officer-role-(\d+)"[^>]*>(.*?)</dd>', page_html, re.S)
    }
    statuses = {
        idx: _strip_tags(raw)
        for idx, raw in re.findall(r'id="officer-status-tag-(\d+)"[^>]*>(.*?)</span>', page_html, re.S)
    }
    officers: list[dict[str, str]] = []
    for idx in sorted(names, key=lambda x: int(x)):
        status = statuses.get(idx, "")
        officers.append({
            "name": names[idx],
            "role": roles.get(idx, ""),
            "status": status,
            "isActive": "resign" not in status.lower(),
        })
    return officers


# --------------------------------------------------------------------------- #
# Fetching / scraping
# --------------------------------------------------------------------------- #

async def fetch_html(url: str, proxy_url: str | None = None, client: Any = None) -> str:
    if client is not None:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text
    try:
        import httpx

        kwargs: dict[str, Any] = {"headers": DEFAULT_HEADERS, "timeout": 25.0, "follow_redirects": True}
        if proxy_url:
            kwargs["proxy"] = proxy_url
        async with httpx.AsyncClient(**kwargs) as c:
            resp = await c.get(url)
            resp.raise_for_status()
            return resp.text
    except ImportError:
        def _get() -> str:
            req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", errors="ignore")

        return await asyncio.to_thread(_get)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


async def _enrich_company(
    hit: dict[str, Any],
    include_officers: bool,
    client: Any,
    proxy_url: str | None,
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    number = hit["companyNumber"]
    profile_url = f"{BASE_URL}/company/{number}"
    async with sem:
        overview: dict[str, Any] = {
            "companyName": hit.get("companyName", ""),
            "companyNumber": number,
            "companyStatus": "",
            "companyType": "",
            "incorporatedOn": hit.get("incorporatedOn", ""),
            "registeredAddress": hit.get("registeredAddress", ""),
            "sicCodes": "",
        }
        try:
            page_html = await fetch_html(profile_url, proxy_url=proxy_url, client=client)
            parsed = parse_company_overview_html(page_html, fallback=hit)
            parsed["companyNumber"] = number
            overview = parsed
        except Exception:
            pass

        active_directors = ""
        officer_count = 0
        if include_officers:
            try:
                off_html = await fetch_html(f"{profile_url}/officers", proxy_url=proxy_url, client=client)
                active_directors, officer_count = parse_officers_html(off_html)
            except Exception:
                active_directors, officer_count = "", 0

    return {
        "companyName": overview.get("companyName") or hit.get("companyName", ""),
        "companyNumber": number,
        "companyStatus": overview.get("companyStatus", ""),
        "companyType": overview.get("companyType", ""),
        "incorporatedOn": overview.get("incorporatedOn", "") or hit.get("incorporatedOn", ""),
        "registeredAddress": overview.get("registeredAddress", "") or hit.get("registeredAddress", ""),
        "sicCodes": overview.get("sicCodes", ""),
        "activeDirectors": active_directors,
        "officerCount": officer_count,
        "profileUrl": profile_url,
        "scrapedAt": _now_iso(),
    }


async def _scrape_companies_async(
    queries: Any = None,
    max_items: int = 5,
    include_officers: bool = True,
    active_only: bool = False,
    proxy_url: str | None = None,
    push_cb: Any = None,
) -> list[dict[str, Any]]:
    if isinstance(queries, str):
        queries = [queries]
    query_list = [str(q).strip() for q in (queries or []) if str(q).strip()] or ["dental clinic"]
    max_items = max(1, min(int(max_items or 5), 500))

    collected: list[dict[str, Any]] = []
    seen: set[str] = set()
    sem = asyncio.Semaphore(6)

    client = None
    ctx = None
    try:
        import httpx

        kwargs: dict[str, Any] = {
            "headers": DEFAULT_HEADERS,
            "timeout": 25.0,
            "follow_redirects": True,
            "limits": httpx.Limits(max_connections=8, max_keepalive_connections=4),
        }
        if proxy_url:
            kwargs["proxy"] = proxy_url
        ctx = httpx.AsyncClient(**kwargs)
        client = await ctx.__aenter__()
    except ImportError:
        client = None

    try:
        for query in query_list:
            page = 1
            while len(collected) < max_items and page <= 50:
                try:
                    search_html = await fetch_html(search_url(query, page), proxy_url=proxy_url, client=client)
                except Exception:
                    break
                hits = parse_search_html(search_html)
                if not hits:
                    break
                new_hits = [h for h in hits if h["companyNumber"] not in seen]
                if not new_hits:
                    break

                # Enrich in chunks and stop as soon as max_items is met.
                # Without activeOnly the chunk is exactly what is still
                # needed; with activeOnly (status unknown until fetched)
                # over-fetch modestly in case some are filtered out.
                idx = 0
                while idx < len(new_hits) and len(collected) < max_items:
                    remaining = max_items - len(collected)
                    chunk_size = remaining if not active_only else min(len(new_hits) - idx, max(5, remaining * 2))
                    chunk = new_hits[idx:idx + chunk_size]
                    idx += chunk_size
                    for h in chunk:
                        seen.add(h["companyNumber"])
                    enriched = await asyncio.gather(
                        *(_enrich_company(h, include_officers, client, proxy_url, sem) for h in chunk)
                    )
                    for item in enriched:
                        if len(collected) >= max_items:
                            break
                        if active_only:
                            status = (item.get("companyStatus") or "").strip().lower()
                            if status and not status.startswith("active"):
                                continue
                        collected.append(item)
                        if push_cb is not None:
                            cont = await push_cb(item)
                            if not cont:
                                return collected
                page += 1
    finally:
        if ctx is not None:
            await ctx.__aexit__(None, None, None)
    return collected


scrape_companies_async = _scrape_companies_async
run_scrape = _scrape_companies_async


class _AwaitableList(list):
    """A list that can also be awaited, so scrape_companies works both as
    `scrape_companies(...)` and `await scrape_companies(...)`."""

    def __await__(self):
        if False:
            yield
        return self


def scrape_companies(
    queries: Any = None,
    max_items: int = 5,
    include_officers: bool = True,
    active_only: bool = False,
    **kwargs: Any,
):
    """Standalone helper (no Apify runtime needed).

    Sync context:  items = scrape_companies(['dental clinic'], max_items=5)
    Async context: items = await scrape_companies(['dental clinic'], max_items=5)
    """
    max_items = kwargs.pop("maxItems", max_items)
    include_officers = kwargs.pop("includeOfficers", include_officers)
    active_only = kwargs.pop("activeOnly", active_only)
    proxy_url = kwargs.pop("proxy_url", None) or kwargs.pop("proxyUrl", None)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        result = asyncio.run(_scrape_companies_async(
            queries, max_items=max_items, include_officers=include_officers,
            active_only=active_only, proxy_url=proxy_url,
        ))
        return _AwaitableList(result)
    return _scrape_companies_async(
        queries, max_items=max_items, include_officers=include_officers,
        active_only=active_only, proxy_url=proxy_url,
    )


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


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    return bool(value)


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await _scrape_companies_async(["dental clinic"], max_items=5, include_officers=True)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        queries = actor_input.get("queries") or ["dental clinic"]
        if isinstance(queries, str):
            queries = [queries]
        max_items = int(actor_input.get("maxItems") or 5)
        include_officers = _as_bool(actor_input.get("includeOfficers"), True)
        active_only = _as_bool(actor_input.get("activeOnly"), False)

        proxy_url = None
        proxy_cfg_in = actor_input.get("proxyConfiguration")
        if isinstance(proxy_cfg_in, dict) and (proxy_cfg_in.get("useApifyProxy") or proxy_cfg_in.get("proxyUrls")):
            proxy_cfg = await Actor.create_proxy_configuration(actor_proxy_input=proxy_cfg_in)
            if proxy_cfg:
                proxy_url = await proxy_cfg.new_url()

        Actor.log.info(f"Starting UK Companies House scrape: queries={queries} maxItems={max_items}")

        async def push_and_charge(item: dict[str, Any]) -> bool:
            await Actor.push_data(item)
            try:
                res = await Actor.charge(event_name='result', count=1)
                if res is not None and getattr(res, "event_charge_limit_reached", False):
                    return False
            except Exception as exc:
                Actor.log.debug(f"Charge skipped: {exc}")
            return True

        items = await _scrape_companies_async(
            queries=queries,
            max_items=max_items,
            include_officers=include_officers,
            active_only=active_only,
            proxy_url=proxy_url,
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Finished UK Companies House scrape: extracted {len(items)} companies.")
