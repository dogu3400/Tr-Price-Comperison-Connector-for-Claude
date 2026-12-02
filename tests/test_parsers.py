"""Offline parser tests with synthetic HTML (no network). Run: python test_parsers.py"""
import json
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import server as s

AKAKCE_HTML = """
<html><body><ul id="APL">
 <li><a href="/cep-telefonu/en-ucuz-iphone-15-128-gb-fiyati,123456.html" title="iPhone 15 128 GB">iPhone 15 128 GB</a>
     <span class="pt">47.999,00 TL</span><span>32 satıcı</span></li>
 <li><a href="/cep-telefonu/en-ucuz-iphone-15-256-gb-fiyati,123457.html" title="iPhone 15 256 GB">iPhone 15 256 GB</a>
     <span class="pt">54.250,50 TL</span></li>
</ul></body></html>"""

CIMRI_HTML = """<html><body><script id="__NEXT_DATA__" type="application/json">""" + json.dumps({
    "props": {"pageProps": {"search": {"products": [
        {"title": "Apple iPhone 15 128GB", "minPrice": 46899.9, "offerCount": 18,
         "urlPath": "/cep-telefonlari/en-ucuz-apple-iphone-15-128gb-fiyatlari,987654"},
        {"title": "iPhone 15 Kılıf", "minPrice": "199,90",
         "urlPath": "/telefon-kiliflari/en-ucuz-iphone-15-kilif-fiyatlari,111"}]}}}
}) + "</script></body></html>"

JSONLD_PRODUCT = """<html><head><script type="application/ld+json">""" + json.dumps({
    "@type": "Product", "name": "Dyson V15",
    "offers": {"@type": "AggregateOffer", "lowPrice": "24999.00", "highPrice": "31999.00", "offerCount": 12,
               "offers": [{"price": "24999.00", "seller": {"name": "Hepsiburada"}, "url": "https://x/1"},
                          {"price": "25499.00", "seller": {"name": "Trendyol"}, "url": "https://x/2"}]}}) + """</script></head><body><h1>Dyson V15</h1></body></html>"""

assert s.parse_price("47.999,00 TL") == 47999.0
assert s.parse_price("₺1.234,5") == 1234.5
assert s.parse_price("12499.90") == 12499.9
assert s.parse_price(199) == 199.0

items, how = s.extract_products(AKAKCE_HTML, "akakce")
assert how == "html-links" and len(items) == 2, (how, items)
assert items[0]["price"] == 47999.0 and items[0]["offer_count"] == 32

items, how = s.extract_products(CIMRI_HTML, "cimri")
assert how == "embedded-json" and len(items) == 2, (how, items)
assert {i["price"] for i in items} == {46899.9, 199.9}

items, how = s.extract_products(JSONLD_PRODUCT, "akakce")
assert how == "json-ld" and items[0]["price"] == 24999.0 and items[0]["offer_count"] == 12

offers = s.extract_offers(JSONLD_PRODUCT, "cimri")
assert offers["title"] == "Dyson V15" and [o["seller"] for o in offers["offers"]] == ["Hepsiburada", "Trendyol"]

print("all parser tests passed")
