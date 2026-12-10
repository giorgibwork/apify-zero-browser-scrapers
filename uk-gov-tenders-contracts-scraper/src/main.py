import asyncio
import datetime
import json
import re
import sys
import urllib.parse
import urllib.request
from typing import Any

CONTRACTS_FINDER_URL = "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search"
FIND_A_TENDER_URL = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
FIND_A_TENDER_BASE = "https://www.find-tender.service.gov.uk"
CONTRACTS_FINDER_BASE = "https://www.contractsfinder.service.gov.uk"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 uk-gov-tenders-scraper/0.1",
    "Accept": "application/json",
}
SOURCE_ALIASES = {
    "both": ["contracts_finder", "find_a_tender"],
    "contracts_finder": ["contracts_finder"],
    "contracts finder": ["contracts_finder"],
    "cf": ["contracts_finder"],
    "find_a_tender": ["find_a_tender"],
    "find a tender": ["find_a_tender"],
    "find-tender": ["find_a_tender"],
    "fts": ["find_a_tender"],
}


def clean_text(value: Any, limit: int | None = None) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if limit and len(text) > limit:
        text = text[:limit].rstrip()
    return text


def _to_number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        num = float(value)
    except (TypeError, ValueError):
        return None
    return int(num) if num == int(num) else num


def default_published_from(days: int = 14) -> str:
    """ISO date (UTC) `days` ago — keeps prefilled health-check runs fresh forever."""
    return (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=days)).isoformat()


def resolve_published_from(published_from: str | None) -> str:
    raw = clean_text(published_from)
    if raw:
        candidate = raw[:10]
        try:
            datetime.date.fromisoformat(candidate)
            return candidate
        except ValueError:
            pass
    return default_published_from()


def _date_only(value: str) -> str:
    return clean_text(value)[:10]


def _buyer_party(release: dict[str, Any]) -> dict[str, Any]:
    for party in release.get("parties") or []:
        if isinstance(party, dict) and "buyer" in (party.get("roles") or []):
            return party
    buyer = release.get("buyer") or {}
    for party in release.get("parties") or []:
        if isinstance(party, dict) and buyer.get("id") and party.get("id") == buyer.get("id"):
            return party
    return {}


def _extract_value(release: dict[str, Any], tender: dict[str, Any]) -> tuple[float | None, str]:
    candidates: list[Any] = []
    if isinstance(tender.get("value"), dict):
        candidates.append(tender["value"])
    for award in release.get("awards") or []:
        if isinstance(award, dict) and isinstance(award.get("value"), dict):
            candidates.append(award["value"])
    for contract in release.get("contracts") or []:
        if isinstance(contract, dict) and isinstance(contract.get("value"), dict):
            candidates.append(contract["value"])
    for cand in candidates:
        amount = _to_number(cand.get("amount"))
        if amount is not None:
            return amount, clean_text(cand.get("currency")) or "GBP"
    if isinstance(tender.get("minValue"), dict):
        amount = _to_number(tender["minValue"].get("amount"))
        if amount is not None:
            return amount, clean_text(tender["minValue"].get("currency")) or "GBP"
    return None, "GBP"


def _cpv_codes(tender: dict[str, Any], release: dict[str, Any]) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()

    def add(entry: Any) -> None:
        if isinstance(entry, dict):
            code = clean_text(entry.get("id"))
        else:
            code = clean_text(entry)
        if code and code not in seen:
            seen.add(code)
            codes.append(code)

    add(tender.get("classification"))
    for entry in tender.get("additionalClassifications") or []:
        add(entry)
    for item in tender.get("items") or []:
        if isinstance(item, dict):
            for entry in item.get("additionalClassifications") or []:
                add(entry)
            add(item.get("classification"))
    for award in release.get("awards") or []:
        if isinstance(award, dict):
            for item in award.get("items") or []:
                if isinstance(item, dict):
                    for entry in item.get("additionalClassifications") or []:
                        add(entry)
    return codes


def _notice_url(release: dict[str, Any], tender: dict[str, Any], source_label: str) -> str:
    urls: list[str] = []
    for doc in tender.get("documents") or []:
        if isinstance(doc, dict) and doc.get("url"):
            urls.append(str(doc["url"]))
    for contract in release.get("contracts") or []:
        if isinstance(contract, dict):
            for doc in contract.get("documents") or []:
                if isinstance(doc, dict) and doc.get("url"):
                    urls.append(str(doc["url"]))
    for doc in release.get("documents") or []:
        if isinstance(doc, dict) and doc.get("url"):
            urls.append(str(doc["url"]))
    for url in urls:
        if "/Notice/" in url:
            return url
    release_id = clean_text(release.get("id"))
    if source_label == "find_a_tender" and release_id:
        return f"{FIND_A_TENDER_BASE}/Notice/{release_id}"
    if release_id:
        # Contracts Finder release ids look like "<uuid>-<suffix>"; the notice page drops the suffix.
        notice_id = release_id.rsplit("-", 1)[0] if release_id.count("-") > 1 else release_id
        return f"{CONTRACTS_FINDER_BASE}/Notice/{notice_id}"
    return urls[0] if urls else ""


def parse_release(release: dict[str, Any], source_label: str, scraped_at: str | None = None) -> dict[str, Any] | None:
    """Normalize one OCDS release (either API) into the output item shape."""
    if not isinstance(release, dict):
        return None
    tender = release.get("tender") if isinstance(release.get("tender"), dict) else {}
    title = clean_text(tender.get("title"))
    ocid = clean_text(release.get("ocid"))
    if not title and not ocid:
        return None

    party = _buyer_party(release)
    contact = party.get("contactPoint") if isinstance(party.get("contactPoint"), dict) else {}
    address = party.get("address") if isinstance(party.get("address"), dict) else {}

    buyer = release.get("buyer") if isinstance(release.get("buyer"), dict) else {}
    buyer_name = clean_text(buyer.get("name")) or clean_text(party.get("name")) or clean_text((party.get("identifier") or {}).get("legalName"))

    value_gbp, currency = _extract_value(release, tender)

    tags = [clean_text(t) for t in (release.get("tag") or []) if clean_text(t)]
    stage = ",".join(tags) if tags else clean_text(tender.get("procurementMethod"))
    status = clean_text(tender.get("status"))
    if not status and release.get("awards"):
        status = clean_text((release["awards"][0] or {}).get("status"))
    if not status and release.get("contracts"):
        status = clean_text((release["contracts"][0] or {}).get("status"))

    tender_period = tender.get("tenderPeriod") if isinstance(tender.get("tenderPeriod"), dict) else {}
    deadline = clean_text(tender_period.get("endDate"))

    region = clean_text(address.get("region")) or clean_text(address.get("locality"))
    if region == "-":
        region = clean_text(address.get("countryName"))

    release_id = clean_text(release.get("id"))
    notice_id = clean_text(tender.get("id")) or release_id

    item: dict[str, Any] = {
        "ocid": ocid,
        "noticeId": notice_id,
        "source": source_label,
        "title": title,
        "status": status,
        "stage": stage,
        "buyerName": buyer_name,
        "valueGbp": value_gbp,
        "currency": currency,
        "publishedDate": clean_text(tender.get("datePublished")) or clean_text(release.get("date")),
        "deadlineDate": deadline,
        "region": region,
        "postcode": clean_text(address.get("postalCode")),
        "cpvCodes": _cpv_codes(tender, release),
        "contactName": clean_text(contact.get("name")),
        "contactEmail": clean_text(contact.get("email")),
        "contactPhone": clean_text(contact.get("telephone")),
        "descriptionSnippet": clean_text(tender.get("description"), limit=300),
        "noticeUrl": _notice_url(release, tender, source_label),
        "scrapedAt": scraped_at or datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    return item


# Friendly aliases for importers/tests.
parse_ocds_release = parse_release
extract_tender = parse_release


def matches_filters(item: dict[str, Any], keyword: str = "", min_value_gbp: int = 0) -> bool:
    kw = clean_text(keyword).lower()
    if kw:
        haystack = " ".join([item.get("title") or "", item.get("descriptionSnippet") or "", item.get("buyerName") or ""]).lower()
        if kw not in haystack:
            return False
    if min_value_gbp and min_value_gbp > 0:
        value = item.get("valueGbp")
        if value is None or float(value) < float(min_value_gbp):
            return False
    return True


def _start_url(source_label: str, published_from_date: str) -> str:
    if source_label == "contracts_finder":
        qs = urllib.parse.urlencode({"size": 50, "publishedFrom": published_from_date})
        return f"{CONTRACTS_FINDER_URL}?{qs}"
    qs = urllib.parse.urlencode({"limit": 50})
    return f"{FIND_A_TENDER_URL}?{qs}"


async def _fetch_json_urllib(url: str) -> dict[str, Any]:
    def _get() -> dict[str, Any]:
        req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(req, timeout=25) as resp:  # noqa: S310 - fixed official API URLs
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    return await asyncio.to_thread(_get)


async def fetch_json_page(client: Any, url: str) -> dict[str, Any]:
    if client is not None:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.json()
    try:
        import httpx
    except ImportError:
        return await _fetch_json_urllib(url)
    async with httpx.AsyncClient(headers=DEFAULT_HEADERS, timeout=25.0, follow_redirects=True, http2=True) as new_client:
        resp = await new_client.get(url)
        resp.raise_for_status()
        return resp.json()


async def scrape_tenders(
    source: str = "contracts_finder",
    keyword: str = "",
    published_from: str = "",
    min_value_gbp: int = 0,
    max_items: int = 10,
    push_cb: Any = None,
    client: Any = None,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    """Scrape UK gov tenders from Contracts Finder and/or Find a Tender OCDS APIs.

    `push_cb`, if given, is awaited once per pushed item and may return False to stop early.
    Returns the collected items (also pushed, in order, when push_cb is set).
    Accepts camelCase aliases (publishedFrom / minValueGbp / maxItems) via kwargs.
    """
    published_from = published_from or str(kwargs.pop("publishedFrom", "") or "")
    min_value_gbp = min_value_gbp or int(kwargs.pop("minValueGbp", 0) or 0)
    max_items = int(kwargs.pop("maxItems", max_items) or max_items)
    sources = SOURCE_ALIASES.get(clean_text(source).lower() or "contracts_finder", ["contracts_finder"])
    published_from_date = resolve_published_from(published_from)
    max_items = max(1, int(max_items or 10))
    scraped_at = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")

    collected: list[dict[str, Any]] = []
    seen: set[str] = set()

    try:
        import httpx
    except ImportError:
        httpx = None  # type: ignore[assignment]

    own_client = None
    active_client = client
    if active_client is None and httpx is not None:
        own_client = httpx.AsyncClient(headers=DEFAULT_HEADERS, timeout=25.0, follow_redirects=True, http2=True)
        active_client = own_client

    try:
        for source_label in sources:
            url: str | None = _start_url(source_label, published_from_date)
            pages = 0
            while url and len(collected) < max_items and pages < 25:
                pages += 1
                payload = await fetch_json_page(active_client, url)
                releases = payload.get("releases") or []
                if not releases:
                    break
                new_on_page = 0
                for release in releases:
                    item = parse_release(release, source_label, scraped_at=scraped_at)
                    if item is None:
                        continue
                    # Find a Tender has no server-side date filter; enforce publishedFrom client-side.
                    if _date_only(item["publishedDate"]) and _date_only(item["publishedDate"]) < published_from_date:
                        continue
                    # Keyword against the FULL description, not just the 300-char snippet.
                    if keyword:
                        kw = clean_text(keyword).lower()
                        full_desc = clean_text((release.get("tender") or {}).get("description") if isinstance(release.get("tender"), dict) else "")
                        haystack = " ".join([item["title"], full_desc, item["buyerName"]]).lower()
                        if kw not in haystack:
                            continue
                    if not matches_filters(item, keyword="", min_value_gbp=min_value_gbp):
                        continue
                    key = (item["ocid"] or item["noticeUrl"] or item["noticeId"]).lower()
                    if not key or key in seen:
                        continue
                    seen.add(key)
                    new_on_page += 1
                    collected.append(item)
                    if push_cb is not None:
                        cont = await push_cb(item)
                        if cont is False:
                            return collected
                    if len(collected) >= max_items:
                        break
                links = payload.get("links") or {}
                next_url = links.get("next") if isinstance(links, dict) else None
                url = str(next_url) if next_url else None
                if new_on_page == 0 and source_label == "find_a_tender" and _date_only(collected[-1]["publishedDate"] if collected else "") < published_from_date:
                    break
    finally:
        if own_client is not None:
            await own_client.aclose()
    return collected


# Alias matching the template actor's helper naming.
run_scrape = scrape_tenders


async def safe_charge(actor_cls: Any, count: int = 1) -> bool:
    charge_fn = getattr(actor_cls, "charge", None)
    if charge_fn is None or count <= 0:
        return True
    try:
        # Per-item pay-per-event charge; count is always 1 from push_and_charge.
        res = await charge_fn(event_name="result", count=1) if count == 1 else await charge_fn(event_name="result", count=count)
        if res is not None and getattr(res, "event_charge_limit_reached", False):
            return False
    except Exception as exc:  # pay-per-event must never crash a run (e.g. local/no billing)
        try:
            actor_cls.log.debug(f"Charge skipped: {exc}")
        except Exception:
            pass
    return True


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await scrape_tenders(source="both", max_items=5)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        source = str(actor_input.get("source") or "contracts_finder")
        keyword = str(actor_input.get("keyword") or "")
        published_from = str(actor_input.get("publishedFrom") or "")
        min_value_gbp = int(actor_input.get("minValueGbp") or 0)
        max_items = int(actor_input.get("maxItems") or 10)

        Actor.log.info(
            f"Starting UK gov tenders scrape: source={source} keyword={keyword!r} "
            f"publishedFrom={resolve_published_from(published_from)} minValueGbp={min_value_gbp} maxItems={max_items}"
        )

        async def push_and_charge(item: dict[str, Any]) -> bool:
            await Actor.push_data(item)
            return await safe_charge(Actor, 1)

        items = await scrape_tenders(
            source=source,
            keyword=keyword,
            published_from=published_from,
            min_value_gbp=min_value_gbp,
            max_items=max_items,
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Finished UK gov tenders scrape: extracted {len(items)} tenders.")
