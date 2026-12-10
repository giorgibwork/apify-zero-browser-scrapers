"""Zero-browser website bug auditor + lead enricher.

Per URL: strict-TLS fetch, SSL-broken fallback (unverified / http) so HTML
and contacts are still harvested, mobile/speed/conversion bug checks, and
direct-contact extraction (homepage + /contact fallback). No headless
Chrome, bodies capped, so this runs in tens of MB of RAM.
"""

import asyncio
import html
import json
import re
import ssl
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

DEFAULT_URLS = [
    "https://example.com",
    "https://www.python.org",
    "https://www.iana.org",
]
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
MAX_BODY_BYTES = 750_000  # cap per page: keeps RAM tiny, contacts/bugs are in first bytes
SLOW_TTFB_MS = 2000

# Canonical order for issuesSummary.
ISSUE_ORDER = [
    "SSL_BROKEN",
    "HTTP_ONLY",
    "NO_MOBILE_VIEWPORT",
    "MOBILE_ZOOM_LOCKED",
    "EOL_PHP",
    "BROKEN_WHATSAPP_07",
    "NO_TAP_TO_CALL",
    "NO_HOME_BOOKING_OR_FORM",
    "SLOW_LOAD",
    "STALE_COPYRIGHT",
]
BUG_WEIGHTS = {
    "SSL_BROKEN": 25,
    "HTTP_ONLY": 20,
    "NO_MOBILE_VIEWPORT": 15,
    "MOBILE_ZOOM_LOCKED": 10,
    "EOL_PHP": 15,
    "BROKEN_WHATSAPP_07": 15,
    "NO_TAP_TO_CALL": 10,
    "NO_HOME_BOOKING_OR_FORM": 10,
    "SLOW_LOAD": 10,
    "STALE_COPYRIGHT": 5,
}
# Highest commercial pain first, for the one-line sales hook.
HOOK_PRIORITY = [
    "SSL_BROKEN",
    "HTTP_ONLY",
    "EOL_PHP",
    "NO_MOBILE_VIEWPORT",
    "BROKEN_WHATSAPP_07",
    "SLOW_LOAD",
    "MOBILE_ZOOM_LOCKED",
    "NO_TAP_TO_CALL",
    "NO_HOME_BOOKING_OR_FORM",
    "STALE_COPYRIGHT",
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
JUNK_EMAIL_PARTS = (
    "wixpress.com",
    "sentry",
    "wordpress",
    "example.com",
    "yourdomain",
    "yourname",
    "your-email",
    "domain.com",
    "website.com",
    "email.com",
    "placeholder",
    "noreply@",
    "no-reply@",
    "sentry.io",
    "unbounce",
    "mailchimp",
    "googleusercontent",
    "facebookmail",
    "hostmaster@",
)
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", "@2x", "@3x")
PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[\s().\-]*\d{3,4}[\s().\-]*\d{3,4}[\s().\-]*\d{0,4}"
    r"|\(\d{2,4}\)\s*\d{3,4}[\s.\-]\d{3,4}"
    r"|07\d{3}[\s\-]?\d{6}|(?:0800|0300)[\s\-]?\d{3}[\s\-]?\d{3})"
)


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def normalize_url(raw: str) -> str:
    url = html.unescape(str(raw or "")).strip()
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url.lstrip("/")
    return url


def domain_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def origin_of(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme and parts.netloc:
        return f"{parts.scheme}://{parts.netloc}"
    return url.rstrip("/")


def is_junk_email(email: str) -> bool:
    e = email.strip().lower().strip("<>.,;\"'")
    if not EMAIL_RE.fullmatch(e):
        return True
    if any(e.endswith(ext) for ext in IMAGE_EXTENSIONS):
        return True
    if any(part in e for part in JUNK_EMAIL_PARTS):
        return True
    local, _, domain = e.partition("@")
    if not local or local in {"test", "info@example", "user", "name"}:
        return True
    if ".." in e or e.startswith(".") or e.endswith("."):
        return True
    if domain in {"example.com", "example.org", "example.net", "domain.com"}:
        return True
    return False


def clean_email(email: str) -> str:
    e = html.unescape(email or "").strip().lower().strip("<>.,;\"'")
    # Strip image-extension suffix artefacts e.g. logo@2x.png
    return "" if is_junk_email(e) else e


def deobfuscate(text: str) -> str:
    t = html.unescape(text or "")
    t = re.sub(r"\s*[\[\(]\s*at\s*[\]\)]\s*", "@", t, flags=re.I)
    t = re.sub(r"\s*[\[\(]\s*dot\s*[\]\)]\s*", ".", t, flags=re.I)
    t = re.sub(r"\s+at\s+(?=[A-Za-z0-9.\-]+\.[A-Za-z]{2,})", "@", t, flags=re.I)
    t = re.sub(r"\s+dot\s+", ".", t, flags=re.I)
    return t


def strip_tags(raw: str) -> str:
    text = re.sub(r"<!--.*?-->", "", raw or "", flags=re.S)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_php_version(*sources: str) -> str:
    """Find e.g. PHP/7.4.33 in a header value or meta generator."""
    for src in sources:
        if not src:
            continue
        m = re.search(r"PHP[/\s](\d+\.\d+(?:\.\d+)?)", src, flags=re.I)
        if m:
            return m.group(1)
    return ""


def php_is_eol(version: str) -> bool:
    if not version:
        return False
    parts = []
    for piece in version.split("."):
        digits = re.match(r"\d+", piece)
        parts.append(int(digits.group()) if digits else 0)
    while len(parts) < 2:
        parts.append(0)
    return tuple(parts[:2]) < (8, 1)


def parse_copyright_year(text: str) -> int | None:
    """Latest year mentioned in a copyright notice (handles ranges)."""
    if not text:
        return None
    years: list[int] = []
    for m in re.finditer(r"(?:©|&copy;|&#169;|copyright)[^<]{0,60}?(\d{4})(?:\s*[-–—]\s*(\d{4}))?", text, flags=re.I):
        years.append(int(m.group(1)))
        if m.group(2):
            years.append(int(m.group(2)))
    years = [y for y in years if 1990 <= y <= 2100]
    return max(years) if years else None


def bug_score_for(issues: list[str]) -> int:
    return min(100, sum(BUG_WEIGHTS.get(i, 0) for i in issues))


def order_issues(issues: set[str] | list[str]) -> list[str]:
    present = set(issues)
    return [i for i in ISSUE_ORDER if i in present]


def sales_hook(domain: str, issues: list[str], http_status: int) -> str:
    d = domain or "This site"
    if http_status == 0:
        return f"{d} did not respond during the audit — worth a quick check-in before visitors hit a dead page."
    top = next((i for i in HOOK_PRIORITY if i in issues), "")
    hooks = {
        "SSL_BROKEN": f"{d} has a broken SSL certificate — browsers warn visitors away; fixing HTTPS alone could recover lost trust and traffic.",
        "HTTP_ONLY": f"{d} still serves pages over plain HTTP — no HTTPS padlock; a secure migration is a clear, quick win.",
        "EOL_PHP": f"{d} runs an end-of-life PHP version — a security and speed risk that a platform upgrade would fix fast.",
        "NO_MOBILE_VIEWPORT": f"{d} has no mobile viewport tag, so phones render it zoomed-out and unreadable — most visitors are on mobile.",
        "BROKEN_WHATSAPP_07": f"{d} links WhatsApp with a local 07 number that breaks outside the UK — international visitors cannot message you.",
        "SLOW_LOAD": f"{d} is slow to first response (over 2s) — every extra second costs enquiries; a speed pass would pay for itself.",
        "MOBILE_ZOOM_LOCKED": f"{d} locks pinch-zoom on mobile — accessibility-hostile and a known conversion killer on phones.",
        "NO_TAP_TO_CALL": f"{d} shows no tap-to-call link — mobile visitors have to copy the number by hand instead of calling in one tap.",
        "NO_HOME_BOOKING_OR_FORM": f"{d} homepage has no booking, form or enquiry path — interested visitors have nowhere to convert.",
        "STALE_COPYRIGHT": f"{d} still shows an old copyright year — a small trust signal that quietly makes the business look dormant.",
    }
    if top in hooks:
        return hooks[top]
    return f"{d} audited clean on mobile, SSL and speed — happy to share the full report if useful."


# --------------------------------------------------------------------------- #
# Contact extraction
# --------------------------------------------------------------------------- #
def _clean_phone(raw: str) -> str:
    phone = re.sub(r"\s+", " ", html.unescape(raw or "")).strip()
    digits = re.sub(r"\D", "", phone)
    if not (7 <= len(digits) <= 15):
        return ""
    if re.fullmatch(r"(19|20)\d{2}", digits):
        return ""
    return phone.strip(" -.,;")


def _instagram_from_hrefs(hrefs: list[str]) -> str:
    for href in hrefs:
        m = re.search(
            r"instagram\.com/([A-Za-z0-9_.]{1,30})/?(?:$|[?#])", href, flags=re.I
        )
        if m and m.group(1).lower() not in {
            "p", "reel", "reels", "explore", "accounts", "stories", "direct", "tv",
        }:
            return f"https://www.instagram.com/{m.group(1)}/"
    return ""


def _linkedin_from_hrefs(hrefs: list[str]) -> str:
    for href in hrefs:
        m = re.search(
            r"linkedin\.com/((?:company|in|school|showcase)/[A-Za-z0-9%._\-]+)", href, flags=re.I
        )
        if m:
            return "https://www.linkedin.com/" + m.group(1).strip("/")
    return ""


def whatsapp_digits(url_or_text: str) -> str:
    s = html.unescape(url_or_text or "")
    m = re.search(r"wa\.me/(\+?\d+)", s)
    if m:
        return re.sub(r"\D", "", m.group(1))
    m = re.search(r"[?&]phone=(\+?[\d\s\-]+)", s)
    if m:
        return re.sub(r"\D", "", m.group(1))
    m = re.search(r"whatsapp[^0-9+]{0,25}(\+?\d[\d\s\-]{6,}\d)", s, flags=re.I)
    if m:
        return re.sub(r"\D", "", m.group(1))
    return ""


def extract_contacts(*html_docs: str) -> dict[str, str]:
    """Merge contacts across docs (home first wins for scalar fields)."""
    result = {"email": "", "phone": "", "instagram": "", "whatsapp": "", "linkedin": ""}
    for doc in html_docs:
        if not doc:
            continue
        raw = html.unescape(doc)
        text_space = deobfuscate(raw)

        hrefs = re.findall(r"""href\s*=\s*["']([^"']+)["']""", raw, flags=re.I)

        if not result["email"]:
            for href in hrefs:
                if href.lower().startswith("mailto:"):
                    candidate = urllib.parse.unquote(href[7:].split("?")[0])
                    cleaned = clean_email(candidate)
                    if cleaned:
                        result["email"] = cleaned
                        break
            if not result["email"]:
                for m in EMAIL_RE.finditer(text_space):
                    cleaned = clean_email(m.group(0))
                    if cleaned:
                        result["email"] = cleaned
                        break

        if not result["phone"]:
            for href in hrefs:
                if href.lower().startswith("tel:"):
                    cleaned = _clean_phone(urllib.parse.unquote(href[4:].split(";")[0]))
                    if cleaned:
                        result["phone"] = cleaned
                        break
            if not result["phone"]:
                plain = strip_tags(text_space)
                for m in PHONE_RE.finditer(plain):
                    cleaned = _clean_phone(m.group(0))
                    if cleaned:
                        result["phone"] = cleaned
                        break

        if not result["whatsapp"]:
            for href in hrefs:
                low = href.lower()
                if "wa.me/" in low or "whatsapp.com" in low or "api.whatsapp.com" in low:
                    result["whatsapp"] = href.strip()
                    break
            if not result["whatsapp"]:
                digits = whatsapp_digits(text_space)
                if digits:
                    result["whatsapp"] = f"https://wa.me/{digits}"

        if not result["instagram"]:
            result["instagram"] = _instagram_from_hrefs(hrefs)
        if not result["linkedin"]:
            result["linkedin"] = _linkedin_from_hrefs(hrefs)
    return result


def has_tap_to_call(doc: str) -> bool:
    return bool(re.search(r"""href\s*=\s*["']tel:""", doc or "", flags=re.I))


def has_home_booking_or_form(doc: str) -> bool:
    raw = doc or ""
    if re.search(r"<form[\s>]", raw, flags=re.I):
        return True
    if re.search(r"<input[\s>]", raw, flags=re.I):
        return True
    # Booking-ish link/button text or href.
    pattern = r"(book(?:ing|now|online)?|appointment|reserve|schedule|enquire|inquiry|get\s+a\s+quote|order\s+now)"
    for m in re.finditer(r"""href\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", raw, flags=re.I | re.S):
        if re.search(pattern, m.group(1), flags=re.I) or re.search(pattern, strip_tags(m.group(2)), flags=re.I):
            return True
    for m in re.finditer(r"<button[^>]*>(.*?)</button>", raw, flags=re.I | re.S):
        if re.search(pattern, strip_tags(m.group(1)), flags=re.I):
            return True
    return False


def page_title_of(doc: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", doc or "", flags=re.I | re.S)
    if not m:
        return ""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip()[:300]


# --------------------------------------------------------------------------- #
# Bug analysis on already-fetched HTML (pure, unit-testable)
# --------------------------------------------------------------------------- #
def analyze_html(
    home_html: str,
    contact_html: str = "",
    *,
    headers: dict[str, str] | None = None,
    ssl_status: str = "OK",
    ttfb_ms: int = 0,
) -> dict[str, Any]:
    headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    home = home_html or ""
    issues: set[str] = set()

    if ssl_status == "BROKEN":
        issues.add("SSL_BROKEN")
    elif ssl_status == "HTTP_ONLY":
        issues.add("HTTP_ONLY")

    # Mobile viewport / zoom lock (homepage).
    viewport = ""
    m = re.search(
        r"""<meta[^>]+name\s*=\s*["']?viewport["']?[^>]*content\s*=\s*["']([^"']*)["']""",
        home,
        flags=re.I,
    )
    if not m:
        m = re.search(
            r"""<meta[^>]+content\s*=\s*["']([^"']*)["'][^>]*name\s*=\s*["']?viewport["']?""",
            home,
            flags=re.I,
        )
    if m:
        viewport = m.group(1)
    if not viewport.strip():
        issues.add("NO_MOBILE_VIEWPORT")
    elif re.search(r"user-scalable\s*=\s*no|maximum-scale\s*=\s*1(?:\.0+)?\b", viewport, flags=re.I):
        issues.add("MOBILE_ZOOM_LOCKED")

    php_version = parse_php_version(
        headers.get("x-powered-by", ""),
        headers.get("x-php-version", ""),
        home,
        contact_html,
    )
    if php_is_eol(php_version):
        issues.add("EOL_PHP")

    copyright_year = parse_copyright_year(home)
    if copyright_year is None:
        copyright_year = parse_copyright_year(contact_html)
    current_year = datetime.now(timezone.utc).year
    if copyright_year is not None and copyright_year <= current_year - 2:
        issues.add("STALE_COPYRIGHT")

    if ttfb_ms >= SLOW_TTFB_MS:
        issues.add("SLOW_LOAD")

    contacts = extract_contacts(home, contact_html)
    wa_digits = whatsapp_digits(contacts.get("whatsapp", ""))
    if wa_digits.startswith("0"):
        issues.add("BROKEN_WHATSAPP_07")

    if home and not has_tap_to_call(home):
        issues.add("NO_TAP_TO_CALL")
    if home and not has_home_booking_or_form(home):
        issues.add("NO_HOME_BOOKING_OR_FORM")

    ordered = order_issues(issues)
    return {
        "issues": ordered,
        "bugScore": bug_score_for(ordered),
        "bugsCount": len(ordered),
        "issuesSummary": "|".join(ordered),
        "phpVersion": php_version,
        "copyrightYear": copyright_year,
        "pageTitle": page_title_of(home),
        "contacts": contacts,
    }


# --------------------------------------------------------------------------- #
# HTTP fetching with strict-first / fallback-second
# --------------------------------------------------------------------------- #
def _is_tls_error(exc: BaseException) -> bool:
    if isinstance(exc, ssl.SSLError):
        return True
    msg = str(exc).lower()
    return any(s in msg for s in ("certificate", "ssl", "tls", "handshake"))


def _make_client(verify: bool, timeout: float):
    """Fresh httpx client; reusing one per URL keeps the /contact fetch on a
    warm connection instead of paying a second TLS handshake."""
    import httpx

    return httpx.AsyncClient(
        verify=verify,
        http2=True,
        follow_redirects=True,
        timeout=timeout,
        headers=DEFAULT_HEADERS,
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
    )


async def _stream_get(client: Any, url: str) -> dict[str, Any]:
    start = time.perf_counter()
    async with client.stream("GET", url) as resp:
        ttfb_ms = int((time.perf_counter() - start) * 1000)
        body = bytearray()
        async for chunk in resp.aiter_bytes():
            body.extend(chunk)
            if len(body) >= MAX_BODY_BYTES:
                break
        encoding = resp.encoding or "utf-8"
        try:
            text = bytes(body[:MAX_BODY_BYTES]).decode(encoding, errors="ignore")
        except (LookupError, UnicodeDecodeError):
            text = bytes(body[:MAX_BODY_BYTES]).decode("utf-8", errors="ignore")
        return {
            "status": int(resp.status_code),
            "finalUrl": str(resp.url),
            "headers": {str(k).lower(): str(v) for k, v in resp.headers.items()},
            "text": text,
            "ttfbMs": ttfb_ms,
        }


async def _fetch_once(
    url: str, timeout: float, verify: bool = True, client: Any = None
) -> dict[str, Any]:
    """One GET via httpx. Returns status/finalUrl/headers/text/ttfbMs."""
    if client is not None:
        return await _stream_get(client, url)
    async with _make_client(verify, timeout) as own_client:
        return await _stream_get(own_client, url)


async def _fetch_with_fallback(
    input_url: str, timeout: float, client: Any = None
) -> tuple[dict[str, Any] | None, str, str, Any]:
    """Strict verify=True first; on TLS failure retry verify=False, then http.

    Returns (result_or_None, sslStatus, error_text, active_client). The
    caller owns (and must close) ``active_client`` — it is the strict client
    on success, or the unverified client after a BROKEN-cert fallback, so a
    follow-up /contact fetch can reuse the warm connection. Any other
    client created here is closed before returning.
    """
    import httpx

    parsed = urllib.parse.urlsplit(input_url)
    is_https = parsed.scheme == "https"
    strict_client = client if client is not None else _make_client(True, timeout)

    def http_variant(u: str) -> str:
        p = urllib.parse.urlsplit(u)
        return urllib.parse.urlunsplit(("http", p.netloc, p.path or "/", p.query, ""))

    # Plain-HTTP input: fetch as-is, flag HTTP_ONLY unless it redirects to HTTPS.
    if not is_https:
        try:
            result = await _fetch_once(input_url, timeout, client=strict_client)
            status = "OK" if urllib.parse.urlsplit(result["finalUrl"]).scheme == "https" else "HTTP_ONLY"
            return result, status, "", strict_client
        except Exception as exc:  # could still be an https-only host
            https_url = http_variant(input_url).replace("http://", "https://", 1)
            try:
                result = await _fetch_once(https_url, timeout, client=strict_client)
                return result, "OK", "", strict_client
            except Exception:
                return None, "HTTP_ONLY", str(exc), strict_client

    # HTTPS input: strict first.
    try:
        result = await _fetch_once(input_url, timeout, client=strict_client)
        if urllib.parse.urlsplit(result["finalUrl"]).scheme != "https":
            return result, "HTTP_ONLY", "", strict_client
        return result, "OK", "", strict_client
    except httpx.TimeoutException as exc:
        return None, "OK", str(exc), strict_client
    except Exception as exc:
        if not (_is_tls_error(exc) or isinstance(exc, httpx.ConnectError)):
            return None, "OK", str(exc), strict_client
        first_error = str(exc)

    # Broken cert / TLS: retry unverified so contacts & bugs still extract.
    insecure_client = _make_client(False, timeout)
    try:
        result = await _fetch_once(input_url, timeout, client=insecure_client)
        await strict_client.aclose()
        return result, "BROKEN", "", insecure_client
    except Exception:
        pass

    # Last resort: plaintext http downgrade on the strict client.
    try:
        result = await _fetch_once(http_variant(input_url), timeout, client=strict_client)
        await insecure_client.aclose()
        return result, "BROKEN", "", strict_client
    except Exception as exc:
        await strict_client.aclose()
        return None, "BROKEN", first_error or str(exc), insecure_client


def empty_item(input_url: str, ssl_status: str, http_status: int = 0, ttfb_ms: int = 0) -> dict[str, Any]:
    return {
        "inputUrl": input_url,
        "finalUrl": "",
        "domain": domain_of(input_url),
        "httpStatus": http_status,
        "sslStatus": ssl_status,
        "ttfbMs": ttfb_ms,
        "pageTitle": "",
        "bugScore": 0,
        "bugsCount": 0,
        "issuesSummary": "",
        "phpVersion": "",
        "copyrightYear": None,
        "email": "",
        "phone": "",
        "instagram": "",
        "whatsapp": "",
        "linkedin": "",
        "salesHook": sales_hook(domain_of(input_url), [], http_status),
        "auditedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


async def audit_one_url(
    raw_url: str,
    *,
    check_contact_page: bool = True,
    timeout_seconds: int = 10,
) -> dict[str, Any]:
    input_url = normalize_url(raw_url)
    if not input_url:
        return empty_item(str(raw_url or ""), "HTTP_ONLY")
    timeout = float(timeout_seconds)

    fetched, ssl_status, _error, active_client = await _fetch_with_fallback(input_url, timeout)
    if fetched is None:
        await active_client.aclose()
        item = empty_item(input_url, ssl_status, http_status=0)
        # Unreachable + broken TLS: still surface SSL_BROKEN as the one bug.
        if ssl_status == "BROKEN":
            item["issuesSummary"] = "SSL_BROKEN"
            item["bugsCount"] = 1
            item["bugScore"] = bug_score_for(["SSL_BROKEN"])
            item["salesHook"] = sales_hook(item["domain"], ["SSL_BROKEN"], 0)
        return item

    home_html = fetched["text"] or ""
    contact_html = ""
    contacts_home = extract_contacts(home_html)
    if check_contact_page and not contacts_home.get("email"):
        contact_url = origin_of(fetched["finalUrl"] or input_url).rstrip("/") + "/contact"
        try:
            # Reuse the warm connection (and its verify mode) for /contact.
            contact = await _fetch_once(contact_url, timeout, client=active_client)
            if contact["status"] < 400:
                contact_html = contact["text"] or ""
        except Exception:
            contact_html = ""
    await active_client.aclose()

    analysis = analyze_html(
        home_html,
        contact_html,
        headers=fetched["headers"],
        ssl_status=ssl_status,
        ttfb_ms=int(fetched["ttfbMs"]),
    )
    contacts = analysis["contacts"]
    domain = domain_of(fetched["finalUrl"]) or domain_of(input_url)

    return {
        "inputUrl": input_url,
        "finalUrl": fetched["finalUrl"] or input_url,
        "domain": domain,
        "httpStatus": int(fetched["status"]),
        "sslStatus": ssl_status,
        "ttfbMs": int(fetched["ttfbMs"]),
        "pageTitle": analysis["pageTitle"],
        "bugScore": analysis["bugScore"],
        "bugsCount": analysis["bugsCount"],
        "issuesSummary": analysis["issuesSummary"],
        "phpVersion": analysis["phpVersion"],
        "copyrightYear": analysis["copyrightYear"],
        "email": contacts.get("email", ""),
        "phone": contacts.get("phone", ""),
        "instagram": contacts.get("instagram", ""),
        "whatsapp": contacts.get("whatsapp", ""),
        "linkedin": contacts.get("linkedin", ""),
        "salesHook": sales_hook(domain, analysis["issues"], int(fetched["status"])),
        "auditedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


async def audit_urls(
    urls: list[Any],
    *,
    check_contact_page: bool = True,
    max_concurrency: int = 8,
    timeout_seconds: int = 10,
    on_item: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
) -> list[dict[str, Any]]:
    """Audit every URL concurrently; returns one item per non-empty URL.

    ``on_item`` (optional) is awaited once per finished item — the Apify
    entry point uses it to push_data + charge per result. Local callers can
    ignore it entirely (no Apify import needed).
    """
    cleaned: list[str] = []
    for entry in urls or []:
        raw = entry.get("url") if isinstance(entry, dict) else entry
        if raw and str(raw).strip():
            cleaned.append(str(raw).strip())

    concurrency = max(1, min(int(max_concurrency or 8), 25))
    timeout = max(3, min(int(timeout_seconds or 10), 30))
    semaphore = asyncio.Semaphore(concurrency)
    push_lock = asyncio.Lock()

    async def _run(raw: str) -> dict[str, Any]:
        async with semaphore:
            try:
                item = await audit_one_url(
                    raw, check_contact_page=check_contact_page, timeout_seconds=timeout
                )
            except Exception:
                item = empty_item(normalize_url(raw), "OK")
            if on_item is not None:
                async with push_lock:
                    try:
                        await on_item(item)
                    except Exception:
                        pass
            return item

    return await asyncio.gather(*[_run(u) for u in cleaned])


# --------------------------------------------------------------------------- #
# Apify entry point
# --------------------------------------------------------------------------- #
async def safe_charge(actor_cls: Any) -> None:
    """Pay-per-event charge for one result; never let billing kill a run."""
    charge_fn = getattr(actor_cls, "charge", None)
    if charge_fn is None:
        return
    try:
        await actor_cls.charge(event_name="result", count=1)
    except Exception as exc:  # noqa: BLE001 - charges are best-effort locally
        try:
            actor_cls.log.debug(f"Charge skipped: {exc}")
        except Exception:
            pass


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await audit_urls(DEFAULT_URLS)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        raw_urls = actor_input.get("urls") or DEFAULT_URLS
        check_contact_page = bool(actor_input.get("checkContactPage", True))
        max_concurrency = int(actor_input.get("maxConcurrency") or 8)
        timeout_seconds = int(actor_input.get("timeoutSeconds") or 10)

        Actor.log.info(
            f"Starting website bug audit: urls={len(raw_urls)} "
            f"concurrency={max_concurrency} timeout={timeout_seconds}s"
        )

        async def push_and_charge(item: dict[str, Any]) -> None:
            await Actor.push_data(item)
            await safe_charge(Actor)

        items = await audit_urls(
            list(raw_urls),
            check_contact_page=check_contact_page,
            max_concurrency=max_concurrency,
            timeout_seconds=timeout_seconds,
            on_item=push_and_charge,
        )
        Actor.log.info(f"Finished website bug audit: audited {len(items)} URLs.")
