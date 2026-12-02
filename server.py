"""
TR Price Compare — MCP connector for Akakçe and Cimri.

Tools exposed to Claude:
  - search_products(query, source, limit)   -> product list from one or both sites
  - compare_prices(query, limit)            -> both sites merged, cheapest first
  - get_product_offers(url, limit)          -> seller-by-seller offers on a product page
  - debug_fetch(url)                        -> raw diagnostics when a site changes its layout

Run locally (Claude Desktop, stdio):   python server.py
Run as a remote connector (HTTP):      python server.py --http --port 8000
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from typing import Any, Iterable
from urllib.parse import quote_plus, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as FastMCP
    _SDK_V2 = True
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP
    _SDK_V2 = False

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

SITES = {
    "akakce": {
        "base": "https://www.akakce.com",
        "search": "https://www.akakce.com/arama/?q={q}",
        # product pages look like /kategori/en-ucuz-...-fiyati,123456.html
        "product_re": re.compile(r"/[^/]+/en-ucuz-[^/]+-fiyati,\d+\.html", re.I),
    },
    "cimri": {
        "base": "https://www.cimri.com",
        "search": "https://www.cimri.com/arama?q={q}",
        # product pages look like /kategori/en-ucuz-...-fiyatlari,123456
        "product_re": re.compile(r"/[^/]+/en-ucuz-[^/?#]+-fiyatlari,\d+", re.I),
    },
}

HEADERS = {
    "User-Agent": os.getenv(
        "PRICE_MCP_UA",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.7",
}

CACHE_TTL = int(os.getenv("PRICE_MCP_CACHE_SECONDS", "600"))
_cache: dict[str, tuple[float, str]] = {}

mcp = FastMCP("tr-price-compare")

# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


async def fetch(url: str) -> str:
    now = time.time()
    hit = _cache.get(url)
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    async with httpx.AsyncClient(
        headers=HEADERS, follow_redirects=True, timeout=20.0, http2=False
    ) as client:
        r = await client.get(url)
        r.raise_for_status()
        _cache[url] = (now, r.text)
        return r.text


def site_of(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    for name in SITES:
        if name in host:
            return name
    return None


# ---------------------------------------------------------------------------
# Price parsing (Turkish format: 12.499,90 TL / ₺12.499,90 / 12499.9)
# ---------------------------------------------------------------------------

_PRICE_RE = re.compile(r"(?:₺\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(?:TL|₺)?", re.I)


def parse_price(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    s = str(value).strip()
    if not s:
        return None
    # plain machine number e.g. "12499.90"
    if re.fullmatch(r"\d+(\.\d+)?", s):
        v = float(s)
        return v if v > 0 else None
    m = _PRICE_RE.search(s)
    if not m:
        return None
    num = m.group(1).replace(".", "").replace(",", ".")
    try:
        v = float(num)
    except ValueError:
        return None
    return v if v > 0 else None


def find_price_text(text: str) -> float | None:
    """Find the first price that is explicitly marked with TL or ₺."""
    m = re.search(r"(?:₺\s*\d[\d.]*(?:,\d{1,2})?|\d[\d.]*(?:,\d{1,2})?\s*(?:TL|₺))", text)
    return parse_price(m.group(0)) if m else None


# ---------------------------------------------------------------------------
# Generic extraction strategies
# ---------------------------------------------------------------------------


def _iter_jsonld(soup: BeautifulSoup) -> Iterable[dict]:
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, list):
                stack.extend(cur)
            elif isinstance(cur, dict):
                yield cur
                for k in ("@graph", "itemListElement", "item", "offers", "mainEntity"):
                    if k in cur:
                        stack.append(cur[k])


def _offer_price(offers: Any) -> tuple[float | None, float | None, int | None]:
    """Return (low, high, count) from a schema.org offers object."""
    if isinstance(offers, list):
        prices = [p for p in (_offer_price(o)[0] for o in offers) if p]
        return (min(prices) if prices else None, max(prices) if prices else None, len(offers))
    if not isinstance(offers, dict):
        return None, None, None
    low = parse_price(offers.get("lowPrice") or offers.get("price"))
    high = parse_price(offers.get("highPrice")) or low
    count = offers.get("offerCount")
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    return low, high, count


def products_from_jsonld(soup: BeautifulSoup, base: str) -> list[dict]:
    out = []
    for node in _iter_jsonld(soup):
        t = node.get("@type")
        types = t if isinstance(t, list) else [t]
        if "Product" not in types:
            continue
        low, high, count = _offer_price(node.get("offers"))
        offers = node.get("offers")
        url = node.get("url") or (offers.get("url") if isinstance(offers, dict) else None)
        out.append(
            {
                "name": node.get("name"),
                "price": low,
                "max_price": high,
                "offer_count": count,
                "url": urljoin(base, url) if url else None,
                "image": node.get("image") if isinstance(node.get("image"), str) else None,
            }
        )
    return [p for p in out if p["name"]]


_NAME_KEYS = ("title", "name", "productName", "product_name")
_PRICE_KEYS = ("minPrice", "lowestPrice", "price", "minimumPrice", "lowPrice", "unitPrice")
_URL_KEYS = ("url", "urlPath", "path", "link", "href", "slug")


def products_from_next_data(soup: BeautifulSoup, base: str, product_re: re.Pattern) -> list[dict]:
    """Walk embedded JSON (Next.js __NEXT_DATA__ / Nuxt / Apollo state) for product-like dicts."""
    blobs = []
    nd = soup.find("script", id="__NEXT_DATA__")
    if nd and nd.string:
        blobs.append(nd.string)
    for s in soup.find_all("script"):
        txt = s.string or ""
        if "window.__" in txt and "{" in txt:
            m = re.search(r"=\s*(\{.*\})\s*;?\s*$", txt.strip(), re.S)
            if m:
                blobs.append(m.group(1))
    out, seen = [], set()
    for blob in blobs:
        try:
            data = json.loads(blob)
        except json.JSONDecodeError:
            continue
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, list):
                stack.extend(cur)
                continue
            if not isinstance(cur, dict):
                continue
            stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
            name = next((cur[k] for k in _NAME_KEYS if isinstance(cur.get(k), str)), None)
            price = next((parse_price(cur[k]) for k in _PRICE_KEYS if cur.get(k) is not None), None)
            url = next((cur[k] for k in _URL_KEYS if isinstance(cur.get(k), str)), None)
            if not (name and price and url):
                continue
            full = urljoin(base, url if url.startswith(("/", "http")) else "/" + url)
            if not product_re.search(urlparse(full).path):
                continue
            if full in seen:
                continue
            seen.add(full)
            count = cur.get("offerCount") or cur.get("merchantCount") or cur.get("offersCount")
            out.append(
                {
                    "name": name.strip(),
                    "price": price,
                    "max_price": parse_price(cur.get("maxPrice") or cur.get("highestPrice")),
                    "offer_count": count if isinstance(count, int) else None,
                    "url": full,
                    "image": cur.get("imageUrl") if isinstance(cur.get("imageUrl"), str) else None,
                }
            )
    return out


def products_from_links(soup: BeautifulSoup, base: str, product_re: re.Pattern) -> list[dict]:
    """Last-resort heuristic: product links + the nearest price text in their card."""
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not product_re.search(href):
            continue
        full = urljoin(base, href.split("?")[0])
        if full in seen:
            continue
        # climb to a reasonably sized card container
        card = a
        for _ in range(5):
            if card.parent is None:
                break
            card = card.parent
            if card.name in ("li", "article") or len(card.get_text(" ", strip=True)) > 60:
                break
        text = card.get_text(" ", strip=True)
        price = find_price_text(text)
        name = (a.get("title") or a.get_text(" ", strip=True) or "").strip()
        if not name:
            img = a.find("img")
            name = (img.get("alt") if img else "") or ""
        if not name or not price:
            continue
        seen.add(full)
        cnt = re.search(r"(\d+)\s*(?:satıcı|mağaza|fiyat)", text, re.I)
        out.append(
            {
                "name": name[:200],
                "price": price,
                "max_price": None,
                "offer_count": int(cnt.group(1)) if cnt else None,
                "url": full,
                "image": None,
            }
        )
    return out


def extract_products(html: str, site: str) -> tuple[list[dict], str]:
    cfg = SITES[site]
    soup = BeautifulSoup(html, "lxml")
    for strategy, fn in (
        ("json-ld", lambda: products_from_jsonld(soup, cfg["base"])),
        ("embedded-json", lambda: products_from_next_data(soup, cfg["base"], cfg["product_re"])),
        ("html-links", lambda: products_from_links(soup, cfg["base"], cfg["product_re"])),
    ):
        items = [p for p in fn() if p.get("price")]
        if items:
            for p in items:
                p["source"] = site
            return items, strategy
    return [], "none"


# ---------------------------------------------------------------------------
# Offer (seller) extraction on a product page
# ---------------------------------------------------------------------------


def extract_offers(html: str, site: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    title = None
    offers: list[dict] = []

    # 1) JSON-LD Product with offers list
    for node in _iter_jsonld(soup):
        t = node.get("@type")
        types = t if isinstance(t, list) else [t]
        if "Product" in types:
            title = title or node.get("name")
            raw = node.get("offers")
            raw_list = raw if isinstance(raw, list) else (raw.get("offers") if isinstance(raw, dict) and isinstance(raw.get("offers"), list) else [])
            for o in raw_list:
                if not isinstance(o, dict):
                    continue
                seller = o.get("seller")
                seller = seller.get("name") if isinstance(seller, dict) else seller
                price = parse_price(o.get("price") or o.get("lowPrice"))
                if price:
                    offers.append({"seller": seller, "price": price, "url": o.get("url")})

    # 2) Heuristic: list items that look like seller rows (contain a TL price and an outbound link)
    if not offers:
        for li in soup.select("li, tr, div[class*='offer'], div[class*='merchant']"):
            text = li.get_text(" ", strip=True)
            if len(text) > 400:
                continue
            price = find_price_text(text)
            if not price:
                continue
            link = li.find("a", href=True)
            img = li.find("img", alt=True)
            seller = (img["alt"] if img else None) or (link.get("title") if link else None)
            if not seller:
                continue
            offers.append(
                {
                    "seller": seller.strip()[:80],
                    "price": price,
                    "url": urljoin(SITES[site]["base"], link["href"]) if link else None,
                }
            )

    if not title:
        h1 = soup.find("h1")
        title = h1.get_text(" ", strip=True) if h1 else None

    # de-duplicate (seller, price), sort cheapest first
    uniq, seen = [], set()
    for o in sorted(offers, key=lambda x: x["price"]):
        key = (o["seller"], o["price"])
        if key not in seen:
            seen.add(key)
            uniq.append(o)
    return {"title": title, "offers": uniq}


# ---------------------------------------------------------------------------
# MCP tools
# ---------------------------------------------------------------------------


async def _search_site(site: str, query: str, limit: int) -> dict:
    url = SITES[site]["search"].format(q=quote_plus(query))
    try:
        html = await fetch(url)
    except httpx.HTTPStatusError as e:
        return {"source": site, "search_url": url, "error": f"HTTP {e.response.status_code} (site may be blocking automated requests)", "products": []}
    except httpx.HTTPError as e:
        return {"source": site, "search_url": url, "error": f"Network error: {e!s}", "products": []}
    items, strategy = extract_products(html, site)
    res = {"source": site, "search_url": url, "parser": strategy, "products": items[:limit]}
    if not items:
        res["error"] = "No products parsed — layout may have changed or a bot check was served. Try debug_fetch on the search_url."
    return res


@mcp.tool()
async def search_products(query: str, source: str = "both", limit: int = 10) -> dict:
    """Search Turkish price comparison sites for a product.

    Args:
        query: Product search text, e.g. "iPhone 15 128 GB" or "Dyson V15".
        source: "akakce", "cimri", or "both" (default).
        limit: Max products per site (1-40).

    Returns lowest listed price in TRY, offer/seller count when available, and product page URLs.
    """
    limit = max(1, min(limit, 40))
    sites = list(SITES) if source == "both" else [source]
    bad = [s for s in sites if s not in SITES]
    if bad:
        return {"error": f"Unknown source {bad}. Use 'akakce', 'cimri' or 'both'."}
    return {"query": query, "currency": "TRY", "results": [await _search_site(s, query, limit) for s in sites]}


@mcp.tool()
async def compare_prices(query: str, limit: int = 10) -> dict:
    """Search both Akakçe and Cimri and return one merged list sorted by lowest price (TRY).

    Use this when the user wants to know where a product is cheapest.
    """
    limit = max(1, min(limit, 40))
    per_site = [await _search_site(s, query, limit) for s in SITES]
    merged = sorted(
        (p for r in per_site for p in r["products"]),
        key=lambda p: p["price"],
    )
    return {
        "query": query,
        "currency": "TRY",
        "cheapest": merged[0] if merged else None,
        "products": merged[: limit * 2],
        "site_status": {r["source"]: r.get("error", f"ok ({len(r['products'])} via {r.get('parser')})") for r in per_site},
        "note": "Search results can include accessories or other variants; check names before concluding.",
    }


@mcp.tool()
async def get_product_offers(url: str, limit: int = 25) -> dict:
    """List seller-by-seller offers on an Akakçe or Cimri product page, cheapest first.

    Args:
        url: A product page URL returned by search_products / compare_prices.
        limit: Max offers to return.
    """
    site = site_of(url)
    if not site:
        return {"error": "URL must be on akakce.com or cimri.com"}
    try:
        html = await fetch(url)
    except httpx.HTTPError as e:
        return {"url": url, "error": str(e)}
    data = extract_offers(html, site)
    data.update({"url": url, "source": site, "currency": "TRY", "offers": data["offers"][:limit]})
    if not data["offers"]:
        data["error"] = "No offers parsed — try debug_fetch on this URL."
    return data


@mcp.tool()
async def debug_fetch(url: str) -> dict:
    """Diagnostics for when parsing fails: HTTP status, page title, which data formats exist on the page."""
    site = site_of(url)
    if not site:
        return {"error": "URL must be on akakce.com or cimri.com"}
    try:
        async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True, timeout=20.0) as c:
            r = await c.get(url)
    except httpx.HTTPError as e:
        return {"error": str(e)}
    soup = BeautifulSoup(r.text, "lxml")
    product_links = [a["href"] for a in soup.find_all("a", href=True) if SITES[site]["product_re"].search(a["href"])]
    return {
        "status": r.status_code,
        "final_url": str(r.url),
        "bytes": len(r.text),
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "jsonld_blocks": len(soup.find_all("script", type="application/ld+json")),
        "has_next_data": bool(soup.find("script", id="__NEXT_DATA__")),
        "product_links_found": len(product_links),
        "sample_product_links": product_links[:5],
        "looks_like_bot_check": bool(re.search(r"cf-chl|captcha|Just a moment|Attention Required", r.text, re.I)),
        "html_head": r.text[:1500],
    }


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true", help="Serve over Streamable HTTP (remote connector)")
    ap.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    args = ap.parse_args()
    if args.http:
        # endpoint: http://HOST:PORT/mcp
        if _SDK_V2:
            mcp.run(transport="streamable-http", host=args.host, port=args.port)
        else:
            mcp.settings.host = args.host
            mcp.settings.port = args.port
            mcp.run(transport="streamable-http")
    else:
        mcp.run()
