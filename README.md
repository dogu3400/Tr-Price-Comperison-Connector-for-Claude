# TR Price Compare — Claude connector for Akakçe & Cimri

An MCP server that lets Claude search **akakce.com** and **cimri.com** and compare prices (TRY).

## Tools
| Tool | What it does |
|---|---|
| `compare_prices(query)` | Searches both sites, merges results, cheapest first |
| `search_products(query, source)` | Search `akakce`, `cimri` or `both` |
| `get_product_offers(url)` | Seller-by-seller prices on a product page |
| `debug_fetch(url)` | Diagnostics if a site changes layout or blocks requests |

Example prompts: *"iPhone 15 128 GB nerede en ucuz?"*, *"Compare Dyson V15 prices and list the sellers on the cheapest listing."*

## Option A — Claude Desktop (local, easiest)
```bash
pip install -r requirements.txt
python test_parsers.py          # offline sanity check
```
Add to `claude_desktop_config.json` (Settings → Developer → Edit Config):
```json
{
  "mcpServers": {
    "tr-price-compare": {
      "command": "python",
      "args": ["/FULL/PATH/TO/tr-price-compare-mcp/server.py"]
    }
  }
}
```
Restart Claude Desktop.

## Option B — Remote connector (claude.ai web + mobile)
1. Deploy somewhere with a public HTTPS URL (Render, Railway, Fly.io, a VPS…):
   ```bash
   docker build -t tr-price-compare . && docker run -p 8000:8000 tr-price-compare
   # or: python server.py --http --port 8000
   ```
2. In claude.ai: **Settings → Connectors → Add custom connector** → URL `https://YOUR-HOST/mcp`.

A server hosted in Turkey (or a TR IP) tends to get fewer blocks from these sites.

## How parsing works
Each page is tried with three strategies, in order: schema.org **JSON-LD** → embedded **page JSON** (`__NEXT_DATA__` etc.) → **HTML heuristics** (product-URL links + nearest "TL/₺" price). Results report which strategy worked (`parser` field). If a site redesigns, run `debug_fetch` and adjust `SITES[...]["product_re"]` or the extractors in `server.py`.

## Settings (env vars)
- `PRICE_MCP_CACHE_SECONDS` — response cache (default 600)
- `PRICE_MCP_UA` — custom User-Agent
- `HOST` / `PORT` — HTTP mode bind address

## Notes
- Scraping can break when sites change markup or add bot checks (Akakçe sometimes serves a Cloudflare challenge). Keep request volume low and personal; review each site's terms of use.
- Search results may include accessories/other variants — Claude is told to check names.
