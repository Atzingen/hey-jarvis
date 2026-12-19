#!/usr/bin/env python3
"""Inventario dei server MCP configurati in OpenCode e attivazione a caldo.

Legge ~/.config/opencode/opencode.json (o JARVIS_OPENCODE_CONFIG, usato nei
test) e restituisce i server con stato attivo/disponibile piu' una descrizione
breve per il pannello. Il toggle riscrive il file in modo atomico; OpenCode
ricarica la configurazione da solo, senza riavvio.

Uso:
  jarvis_mcp.py json                 lista JSON per la UI
  jarvis_mcp.py list                 tabella testuale
  jarvis_mcp.py toggle <nome>        inverte attivo/disponibile
  jarvis_mcp.py enable|disable <nome>
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

DEFAULT_CONFIG = Path.home() / ".config/opencode/opencode.json"

CATALOG = {
    "obscura": {
        "title": "Obscura",
        "category": "web",
        "desc": {
            "it": "Browser web autonomo con 38 strumenti: naviga, legge pagine, click, form, screenshot, PDF.",
            "pt": "Navegador web autônomo com 38 ferramentas: navega, lê páginas, clique, formulário, screenshot, PDF.",
            "en": "Standalone web browser with 38 tools: navigate, read pages, click, forms, screenshots, PDF.",
        },
        "examples": "navigate · snapshot · click · screenshot",
    },
    "exa": {
        "title": "Exa",
        "category": "web",
        "desc": {
            "it": "Ricerca web e lettura pagine con Exa (remoto, nessuna chiave locale).",
            "pt": "Busca web e leitura de páginas com Exa (remoto, sem chave local).",
            "en": "Web search and page reading with Exa (remote, no local key).",
        },
        "examples": "web_search_exa · web_fetch_exa",
    },
    "fetch": {
        "title": "Fetch",
        "category": "web",
        "desc": {
            "it": "Pagina web convertita in Markdown, server MCP ufficiale.",
            "pt": "Página web convertida em Markdown, servidor MCP oficial.",
            "en": "Web page converted to Markdown, official MCP server.",
        },
        "examples": "fetch",
    },
    "filesystem": {
        "title": "Filesystem",
        "category": "locale",
        "desc": {
            "it": "Legge e scrive file in ~/.cache/hey-er0s-research e Projects/hey-er0s.",
            "pt": "Lê e escreve arquivos em ~/.cache/hey-er0s-research e Projects/hey-er0s.",
            "en": "Reads and writes files in ~/.cache/hey-er0s-research and Projects/hey-er0s.",
        },
        "examples": "read_text_file · write_file · search_files",
    },
    "git": {
        "title": "Git",
        "category": "locale",
        "desc": {
            "it": "Git del repo hey-er0s: status, log, diff, branch.",
            "pt": "Git do repo hey-er0s: status, log, diff, branch.",
            "en": "Git for the hey-er0s repo: status, log, diff, branch.",
        },
        "examples": "git_status · git_log · git_diff",
    },
    "memory": {
        "title": "Memory",
        "category": "locale",
        "desc": {
            "it": "Memoria persistente locale (grafo JSONL in ~/.local/share/er0s-memory).",
            "pt": "Memória persistente local (grafo JSONL em ~/.local/share/er0s-memory).",
            "en": "Local persistent memory (JSONL graph in ~/.local/share/er0s-memory).",
        },
        "examples": "create_entities · search_nodes · read_graph",
    },
    "gsc": {
        "title": "Google Search Console",
        "category": "seo",
        "desc": {
            "it": "Search Console: proprietà, rendimento, ispezione URL, sitemap, cali di traffico.",
            "pt": "Search Console: propriedades, desempenho, inspeção de URL, sitemap, quedas de tráfego.",
            "en": "Search Console: properties, performance, URL inspection, sitemaps, traffic drops.",
        },
        "examples": "list_properties · get_performance_overview · inspect_url_enhanced",
    },
    "seo": {
        "title": "SEO",
        "category": "seo",
        "desc": {
            "it": "Audit SEO, Google, GA4, GTM, Bing, IndexNow, opportunità e duplicati.",
            "pt": "Auditoria SEO, Google, GA4, GTM, Bing, IndexNow, oportunidades e duplicados.",
            "en": "SEO audit, Google, GA4, GTM, Bing, IndexNow, opportunities and duplicates.",
        },
        "examples": "seo_audit · seo_stato · seo_google",
    },
    "bing-webmaster": {
        "title": "Bing Webmaster",
        "category": "seo",
        "desc": {
            "it": "Bing Webmaster Tools: query, crawl, backlink, IndexNow, invio URL.",
            "pt": "Bing Webmaster Tools: consultas, crawl, backlinks, IndexNow, envio de URLs.",
            "en": "Bing Webmaster Tools: queries, crawl, backlinks, IndexNow, URL submission.",
        },
        "examples": "query_stats · url_info · indexnow",
    },
    "stitch": {
        "title": "Stitch",
        "category": "design",
        "desc": {
            "it": "Design UI con Google Stitch: progetti, schermate, design system, codice.",
            "pt": "Design de UI com Google Stitch: projetos, telas, design system, código.",
            "en": "UI design with Google Stitch: projects, screens, design system, code.",
        },
        "examples": "projects · screens · code",
    },
    "duckduckgo": {
        "title": "DuckDuckGo",
        "category": "web",
        "desc": {
            "it": "Ricerca DuckDuckGo; bloccata dal fingerprint TLS finché manca l'extra [browser].",
            "pt": "Busca DuckDuckGo; bloqueada pelo fingerprint TLS enquanto falta o extra [browser].",
            "en": "DuckDuckGo search; blocked by TLS fingerprint until the [browser] extra is installed.",
        },
        "examples": "search · fetch_content",
    },
    "context7": {
        "title": "Context7",
        "category": "sviluppo",
        "desc": {
            "it": "Documentazione aggiornata delle librerie via Upstash.",
            "pt": "Documentação atualizada de bibliotecas via Upstash.",
            "en": "Up-to-date library documentation via Upstash.",
        },
        "examples": "resolve-library-id · query-docs",
    },
    "context-mode": {
        "title": "Context Mode",
        "category": "sviluppo",
        "desc": {
            "it": "Modalità contesto per agenti OpenCode.",
            "pt": "Modo de contexto para agentes OpenCode.",
            "en": "Context mode for OpenCode agents.",
        },
        "examples": "context",
    },
    "drawio": {
        "title": "Draw.io",
        "category": "design",
        "desc": {
            "it": "Diagrammi Draw.io generati da MCP.",
            "pt": "Diagramas Draw.io gerados por MCP.",
            "en": "Draw.io diagrams generated over MCP.",
        },
        "examples": "drawio",
    },
    "skill-seeker": {
        "title": "Skill Seeker",
        "category": "agenti",
        "desc": {
            "it": "Cerca skill dagli agenti su soliso via SSH.",
            "pt": "Busca skills dos agentes em soliso via SSH.",
            "en": "Searches agent skills on soliso over SSH.",
        },
        "examples": "skill_search",
    },
    "trendradar": {
        "title": "TrendRadar",
        "category": "notizie",
        "desc": {
            "it": "Trend e notizie dal server locale 127.0.0.1:3333.",
            "pt": "Trends e notícias do servidor local 127.0.0.1:3333.",
            "en": "Trends and news from local server 127.0.0.1:3333.",
        },
        "examples": "trends",
    },
    "security-lab": {
        "title": "Security Lab",
        "category": "sicurezza",
        "desc": {
            "it": "Red team locale (server MCP security-lab).",
            "pt": "Red team local (servidor MCP security-lab).",
            "en": "Local red team (security-lab MCP server).",
        },
        "examples": "redteam",
    },
    "rea": {
        "title": "Rea",
        "category": "agenti",
        "desc": {
            "it": "Agente Rea via npx.",
            "pt": "Agente Rea via npx.",
            "en": "Rea agent via npx.",
        },
        "examples": "rea",
    },
    "rust-anything": {
        "title": "Rust Anything",
        "category": "sviluppo",
        "desc": {
            "it": "Porting e generazione codice Rust.",
            "pt": "Porte e geração de código Rust.",
            "en": "Rust porting and code generation.",
        },
        "examples": "rust-anything",
    },
    "blender": {
        "title": "Blender",
        "category": "grafica",
        "desc": {
            "it": "Controllo di Blender da MCP.",
            "pt": "Controle do Blender via MCP.",
            "en": "Blender control over MCP.",
        },
        "examples": "blender",
    },
}

FALLBACK_DESC = {
    "it": "Server MCP configurato in OpenCode.",
    "pt": "Servidor MCP configurado no OpenCode.",
    "en": "MCP server configured in OpenCode.",
}


def config_path() -> Path:
    override = os.environ.get("JARVIS_OPENCODE_CONFIG", "").strip()
    return Path(override).expanduser() if override else DEFAULT_CONFIG


def load_servers(path: Path | None = None) -> dict:
    path = path or config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    servers = data.get("mcp", {}).get("servers", {})
    return servers if isinstance(servers, dict) else {}


def inventory(path: Path | None = None) -> list[dict]:
    rows = []
    for name, cfg in load_servers(path).items():
        if not isinstance(cfg, dict):
            continue
        meta = CATALOG.get(name, {})
        desc = meta.get("desc", FALLBACK_DESC)
        examples = meta.get("examples", "")
        rows.append({
            "name": name,
            "title": meta.get("title", name),
            "category": meta.get("category", "altro"),
            "active": not bool(cfg.get("disabled", False)),
            "kind": str(cfg.get("type", "local")),
            "desc_it": desc.get("it", FALLBACK_DESC["it"]),
            "desc_pt": desc.get("pt", FALLBACK_DESC["pt"]),
            "desc_en": desc.get("en", FALLBACK_DESC["en"]),
            "examples_it": examples,
            "examples_pt": examples,
            "examples_en": examples,
        })
    rows.sort(key=lambda row: (0 if row["active"] else 1, row["title"].lower()))
    return rows


def set_enabled(name: str, enabled: bool, path: Path | None = None) -> tuple[int, str]:
    path = path or config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return 1, f"config non leggibile: {exc}"
    servers = data.setdefault("mcp", {}).setdefault("servers", {})
    if name not in servers or not isinstance(servers[name], dict):
        return 2, f"server sconosciuto: {name}"
    servers[name]["disabled"] = not enabled
    try:
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".opencode-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except OSError as exc:
        return 1, f"scrittura fallita: {exc}"
    state = "attivo" if enabled else "disponibile"
    return 0, f"{name}: {state}"


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "list"
    if cmd == "json":
        print(json.dumps(inventory(), ensure_ascii=False, separators=(",", ":")))
        return 0
    if cmd == "list":
        for row in inventory():
            mark = "●" if row["active"] else "○"
            state = "attivo" if row["active"] else "disponibile"
            print(f"{mark} {row['title']:22} {row['name']:16} {state}")
        return 0
    if cmd == "toggle" and len(argv) > 2:
        name = argv[2]
        servers = load_servers()
        if name not in servers or not isinstance(servers[name], dict):
            print(f"server sconosciuto: {name}", file=sys.stderr)
            return 2
        current = not bool(servers[name].get("disabled", False))
        code, msg = set_enabled(name, not current)
        print(msg)
        return code
    if cmd in ("enable", "disable") and len(argv) > 2:
        code, msg = set_enabled(argv[2], cmd == "enable")
        print(msg)
        return code
    print("uso: jarvis mcp json|list|toggle <nome>|enable <nome>|disable <nome>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
