# Strumenti liberi per Er0s (19/12/2026)

Configurazione MCP globale in `~/.config/opencode/opencode.json` (backup `opencode.json.prima-free-mcp-20261219`). OpenCode ricarica la config a caldo: i server compaiono in `opencode mcp list` e nel catalogo `tools.*`.

## Server MCP attivi e provati dal vivo con Er0s (`ask_model`)

| Server | Cosa fa | Comando | Prova |
| --- | --- | --- | --- |
| `obscura` | browser vero, 38 tool MCP: naviga, snapshot, click, form, screenshot, PDF, cookie, rete, console | `/home/autcir/.local/bin/obscura mcp` | `browser_navigate` su example.com, risposta in 4.6 s |
| `exa` | ricerca web e fetch remoto | `https://mcp.exa.ai/mcp` | `web_search_exa` ha trovato i titoli veri di OpenCode docs |
| `fetch` | pagina web in markdown (server di riferimento MCP) | `uvx mcp-server-fetch` | titolo di example.com restituito in 29.2 s |
| `filesystem` | lettura/scrittura file confinata a `.cache/hey-er0s-research` e `Projects/hey-er0s` | `npx -y @modelcontextprotocol/server-filesystem ...` | prime righe di `llms.txt` lette in 3.0 s |
| `git` | 15 tool git confinati a `Projects/hey-er0s` | `uvx mcp-server-git --repository /home/autcir/Projects/hey-er0s` | `git_status` ha risposto `stable` in 4.4 s |
| `memory` | grafo locale persistente in JSONL | `npx -y @modelcontextprotocol/server-memory`, `MEMORY_FILE_PATH=~/.local/share/er0s-memory/memory.jsonl` | entità `Er0sTest` creata e ritrovata in 14.2 s |

I cinque server nuovi non richiedono chiavi né cookie e mandano dati fuori solo per il loro scopo (fetch/duckduckgo verso il sito richiesto; filesystem, git e memory restano in locale).

## Valutati ma non attivati

- `duckduckgo` (uvx `duckduckgo-mcp-server`): connesso, ma la ricerca torna vuota per blocchetto anti-bot di DuckDuckGo (HTTP 202 al client httpx). Serve l'extra `[browser]` (`pip install "duckduckgo-mcp-server[browser]"`): nuova dipendenza, non installata senza ok di Ciro. `exa` copre già la ricerca web.
- `agent-reach`: installato in `~/.local/bin/agent-reach` (uv tool, read-only, immissione solo pubblica). Provato su V2EX. Da usare via shell, non come MCP.
- `last30days` (skill): richiede Node/Python e può usare chiavi opzionali (`SCRAPECREATORS_API_KEY` e altre); regola di ispezione segnala hook `Stop`, `FROM_BROWSER`, ScrapeCreators. Non attivata.
- `browser-use`: Python + Playwright/Chromium + proprio loop LLM; duplica quelle di Er0s ed è pesante. Scartato.
- `mcpfs`: solo mount filesystem client (demo, non produzione). Non è un server MCP.

## findfreeapi.com (scraper agente, 19/12/2026)

- 1086 API indicizzate, 47 categorie, 629+ zero-auth.
- Report: `~/.cache/hey-er0s-research/findfreeapi-report.md`
- Dati: `~/.cache/hey-er0s-research/findfreeapi/findfreeapi-raw.json` e `findfreeapi-useful.json` (47 API annotate con `utile_per`, `auth_label`, `note`).
- `dump-all-apis.json` risponde 403 (blacklist anti-scraping): i dati vengono da `llms-full.txt`.
- Utili subito per Er0s: `jina-ai-reader` (URL in markdown, zero-auth), `open-meteo` (meteo, zero-auth), `hacker-news-api`, `libretranslate`, `ipify`, `ip-api`, `nominatim`, `frankfurter`, `eu-vies-vat-verification`, `dummyjson`, `jsonplaceholder`, `httpbin`.
