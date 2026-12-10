import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}


def _norm_store(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    p = urlparse(u)
    return f"{p.scheme}://{p.netloc}".rstrip("/")


def _to_float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)).strip()


def flatten_product(store_base: str, prod: dict[str, Any], include_variants: bool = True) -> dict[str, Any]:
    handle = prod.get("handle") or ""
    variants = prod.get("variants") or []
    prices = [p for p in (_to_float(v.get("price")) for v in variants) if p is not None]
    compares = [c for c in (_to_float(v.get("compare_at_price")) for v in variants) if c is not None and c > 0]
    p_min = min(prices) if prices else None
    p_max = max(prices) if prices else None
    c_min = min(compares) if compares else None
    discount = round((1.0 - p_min / c_min) * 100.0, 1) if (p_min is not None and c_min and c_min > p_min) else 0.0
    in_stock = any(bool(v.get("available")) for v in variants) if variants else False
    skus = [str(v.get("sku")).strip() for v in variants if v.get("sku")]
    imgs = [im.get("src") for im in (prod.get("images") or []) if im.get("src")]
    tags = prod.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]

    rec: dict[str, Any] = {
        "store": urlparse(store_base).netloc,
        "productId": prod.get("id"),
        "title": prod.get("title") or "",
        "handle": handle,
        "productUrl": f"{store_base}/products/{handle}" if handle else store_base,
        "vendor": prod.get("vendor") or "",
        "productType": prod.get("product_type") or "",
        "tags": tags,
        "priceMin": p_min,
        "priceMax": p_max,
        "compareAtPriceMin": c_min,
        "discountPercent": discount,
        "inStock": in_stock,
        "variantCount": len(variants),
        "skus": skus,
        "primaryImage": imgs[0] if imgs else "",
        "images": imgs,
        "descriptionText": _strip_html(prod.get("body_html") or "")[:600],
        "publishedAt": prod.get("published_at") or "",
        "updatedAt": prod.get("updated_at") or "",
        "scrapedAt": datetime.now(timezone.utc).isoformat(),
    }
    if include_variants:
        rec["variants"] = [
            {
                "id": v.get("id"),
                "title": v.get("title"),
                "sku": v.get("sku") or "",
                "price": _to_float(v.get("price")),
                "compareAtPrice": _to_float(v.get("compare_at_price")),
                "available": bool(v.get("available")),
                "grams": v.get("grams"),
            }
            for v in variants
        ]
    return rec


async def scrape_shopify(
    store_urls: list[str],
    collection_handle: str = "",
    max_items: int = 25,
    include_variants: bool = True,
    only_available: bool = False,
    proxy_url: str | None = None,
    push_cb=None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    client_kwargs: dict[str, Any] = {"headers": DEFAULT_HEADERS, "timeout": 20.0, "follow_redirects": True, "http2": True}
    if proxy_url:
        client_kwargs["proxy"] = proxy_url

    async with httpx.AsyncClient(**client_kwargs) as client:
        for raw_url in store_urls:
            if len(results) >= max_items:
                break
            base = _norm_store(raw_url)
            if not base:
                continue
            col = (collection_handle or "").strip().strip("/")
            endpoint = f"{base}/collections/{col}/products.json" if col else f"{base}/products.json"
            page = 1
            while len(results) < max_items:
                limit = min(250, max(10, max_items - len(results)))
                resp = await client.get(endpoint, params={"limit": limit, "page": page})
                if resp.status_code != 200:
                    break
                data = resp.json()
                products = data.get("products") or []
                if not products:
                    break
                for prod in products:
                    if len(results) >= max_items:
                        break
                    item = flatten_product(base, prod, include_variants=include_variants)
                    if only_available and not item["inStock"]:
                        continue
                    results.append(item)
                    if push_cb is not None:
                        keep_going = await push_cb(item)
                        if keep_going is False:
                            return results
                if len(products) < limit:
                    break
                page += 1
    return results


async def main() -> None:
    if "--local-test" in sys.argv:
        items = await scrape_shopify(["https://www.allbirds.com"], max_items=5)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return

    from apify import Actor

    async with Actor:
        inp = await Actor.get_input() or {}
        store_urls = inp.get("storeUrls") or ["https://www.allbirds.com"]
        if isinstance(store_urls, str):
            store_urls = [store_urls]
        collection_handle = inp.get("collectionHandle") or ""
        max_items = int(inp.get("maxItems") or 25)
        include_variants = bool(inp.get("includeVariants", True))
        only_available = bool(inp.get("onlyAvailable", False))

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

        items = await scrape_shopify(
            store_urls=store_urls,
            collection_handle=collection_handle,
            max_items=max_items,
            include_variants=include_variants,
            only_available=only_available,
            proxy_url=proxy_url,
            push_cb=push_and_charge,
        )
        Actor.log.info(f"Extracted {len(items)} Shopify products.")
