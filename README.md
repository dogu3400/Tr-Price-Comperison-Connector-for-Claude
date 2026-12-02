# 🇹🇷 TR Price Compare — Claude connector for Akakçe & Cimri

Lets Claude search **akakce.com** and **cimri.com** and compare prices in TRY. Works in the Claude **mobile app**, web and desktop.

## 1 · Deploy (one tap)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/dogu3400/Tr-Price-Comperison-Connector-for-Claude)

Tap the button → sign in to Render → **Apply**. Wait until the service says **Live** (≈3–5 min).
Copy its address, e.g. `https://tr-price-compare-xxxx.onrender.com`.

## 2 · Add to Claude

claude.ai → **Settings → Connectors → Add custom connector**
- Name: `TR Price Compare`
- URL: `https://YOUR-ADDRESS.onrender.com/mcp`  ← don't forget **/mcp**
- No authentication needed.

## 3 · Use it

Turn the connector on in a chat and ask, e.g.
- *"AirPods Pro 2 Akakçe ve Cimri'de nerede en ucuz?"*
- *"Compare Dyson V15 prices and list the sellers on the cheapest one."*

| Tool | What it does |
|---|---|
| `compare_prices` | Both sites, merged, cheapest first |
| `search_products` | Search `akakce`, `cimri` or `both` |
| `get_product_offers` | Every seller and price on a product page |
| `debug_fetch` | Diagnostics if a site blocks or changes layout |

---

## Other ways to run it

**Any host, no Docker** — set the start command to:
```
bash start.sh
```
(build command can be empty or `echo ok`). It installs dependencies with the same Python that runs the server.

**Docker anywhere:** `docker build -t tr-price-compare . && docker run -p 8000:8000 tr-price-compare`

**Claude Desktop (local):** `pip install -r requirements.txt`, then in `claude_desktop_config.json`:
```json
{ "mcpServers": { "tr-price-compare": { "command": "python3", "args": ["/FULL/PATH/server.py"] } } }
```

## Troubleshooting
- **Free Render plan sleeps** when idle → first request after a break takes ~30–60 s.
- **Empty results:** ask Claude to run `debug_fetch` on the search URL. `looks_like_bot_check: true` means the site is blocking the server's IP; a Turkish VPS helps.
- **Render picked Rust / "module not found" errors:** delete the service and use the Deploy button above (Docker), or set the start command to `bash start.sh`.

## Settings (environment variables)
`PRICE_MCP_CACHE_SECONDS` (default 600) · `PRICE_MCP_UA` · `PORT`

## Notes
Scraping can break when the sites change; keep usage light and personal and review each site's terms of use. Search results may include accessories or other variants.
