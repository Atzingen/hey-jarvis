#!/usr/bin/env python3
"""Catalogo modelli letto dal vivo dai CLI, per la schermata impostazioni.

- OpenCode: `opencode models` (tutti i modelli dei provider configurati).
- Claude: ultimo catalogo in ~/.claude/cache/model-catalog/.
- Codex: ~/.codex/models_cache.json.

Nessuna lista scritta a mano: se un provider aggiunge un modello, compare
al primo aggiornamento (apertura del pannello o dopo un salvataggio).

Uso:
  jarvis_models.py json    lista JSON per la UI (gruppi per provider)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

OPENCODE_CONFIG = Path(os.environ.get("JARVIS_OPENCODE_CONFIG", "") or
                       (Path.home() / ".config/opencode/opencode.json"))
CLAUDE_CATALOG_DIR = Path.home() / ".claude/cache/model-catalog"
CODEX_CACHE = Path.home() / ".codex/models_cache.json"

# Solo ordinamento e note brevi: i modelli arrivano dal CLI, questa lista non
# aggiunge voci. Chi non c'e' finisce in coda alfabetico.
OPENVIDIA_ORDER = [
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "qwen/qwen4-35b-a3b",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "moonshotai/kimi-k3.1-pro",
    "mistralai/mistral-large-4-1t-a52b",
    "thinkingmachines/inkling-2-small",
    "google/gemma-3-12b-it",
    "z-ai/glm-5.3-flash",
    "minimaxai/minimax-m3.1-flash",
    "stepfun-ai/step-5-preview",
    "poolside/laguna-xs-2.1",
    "nvidia/nemotron-3.5-bolt-e4b",
    "thinkingmachines/inkling-2-mini",
    "google/gemma-3-4b-it",
    "nvidia/nemotron-3.5-decision-8b",
    "bigcode/starcoder2-15b",
]
NOTES = {
    "nvidia/nemotron-3.5-super-vl-120b-a12b": "equilibrato, il migliore",
    "nvidia/nemotron-3.5-lightning-30b-a3b": "veloce",
    "qwen/qwen4-35b-a3b": "equilibrato",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning": "veloce",
    "moonshotai/kimi-k3.1-pro": "ragionamento, lento",
    "mistralai/mistral-large-4-1t-a52b": "revisore",
    "nvidia/nemotron-3.5-bolt-e4b": "veloce, testo corto",
    "google/gemma-3-4b-it": "piccolo",
}
LABELS = {
    "nvidia/nemotron-3-ultra-550b-a55b": "Nemotron 3 Ultra 550B",
    "nvidia/nemotron-3.5-lightning-30b-a3b": "Nemotron 3.5 Lightning 30B",
    "qwen/qwen4-35b-a3b": "Qwen4 35B A3B",
    "stepfun-ai/step-5-preview": "Step 5 Preview",
    "poolside/laguna-xs-2.1": "Laguna XS 2.1",
    "minimaxai/minimax-m3.1-flash": "MiniMax M3.1 Flash",
    "nvidia/nemotron-3.5-decision-8b": "Nemotron 3.5 Decision 8B",
    "thinkingmachines/inkling-2-mini": "Inkling 2 Mini",
    "google/gemma-3-12b-it": "Gemma 3 12B",
    "google/gemma-3-4b-it": "Gemma 3 4B",
}


def opencode_models() -> list[dict]:
    """Tutti i modelli che `opencode models` dichiara disponibili adesso."""
    try:
        out = subprocess.run(["opencode", "models"], capture_output=True, text=True,
                             timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    ids = [line.strip() for line in out.splitlines()
           if "/" in line and not line.startswith((" ", "\t"))]
    # Nomi leggibili dalla configurazione OpenCode (facoltativi).
    names: dict[str, str] = {}
    try:
        data = json.loads(OPENCODE_CONFIG.read_text(encoding="utf-8"))
        for provider, block in (data.get("provider") or {}).items():
            for model, info in ((block or {}).get("models") or {}).items():
                if isinstance(info, dict) and info.get("name"):
                    names[f"{provider}/{model}"] = str(info["name"])
    except (OSError, ValueError, AttributeError):
        pass
    rows = []
    seen = set()
    for model_id in ids:
        if model_id in seen:
            continue
        seen.add(model_id)
        provider, _, rest = model_id.partition("/")
        raw_name = names.get(model_id, "")
        label = LABELS.get(rest) if provider == "openvidia" else ""
        if not label:
            label = raw_name.split(" (")[0].strip() if raw_name else rest.rsplit("/", 1)[-1]
        note = NOTES.get(rest, "") if provider == "openvidia" else ""
        rows.append({"id": model_id, "label": label, "note": note,
                     "provider": provider})

    def rank(row: dict) -> tuple[int, int, str]:
        provider = row["provider"]
        if provider == "openvidia":
            rest = row["id"].split("/", 1)[1]
            try:
                pos = OPENVIDIA_ORDER.index(rest)
            except ValueError:
                pos = len(OPENVIDIA_ORDER)
            return (0, pos, row["id"])
        if provider == "opencode":
            return (1, 0, row["id"])
        return (2, 0, f"{provider}/{row['id']}")

    rows.sort(key=rank)
    return rows


def _pretty_claude(model_id: str) -> str:
    tail = model_id.removeprefix("claude-")
    parts = [p for p in tail.split("-") if p]
    # "claude-opus-5-5" -> "Claude Opus 5.5"; drop snapshot dates like 20251001.
    parts = [p for p in parts if not (p.isdigit() and len(p) == 8)]
    name = [p for p in parts if not p.isdigit()]
    nums = [p for p in parts if p.isdigit()]
    label = " ".join(p.capitalize() for p in name)
    if nums:
        label = (label + " " + ".".join(nums)).strip()
    return ("Claude " + label).strip()


def claude_models() -> list[dict]:
    """Catalogo vivo di Claude Code (ultimo file scritto dalla cache)."""
    try:
        files = sorted(CLAUDE_CATALOG_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime,
                       reverse=True)
    except OSError:
        files = []
    for path in files:
        if path.name.endswith(".badges.json"):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        catalog = data.get("catalog") or {}
        config = catalog.get("config") if isinstance(catalog, dict) else {}
        models = (config or {}).get("models") if isinstance(config, dict) else None
        if not isinstance(models, list):
            continue
        rows = []
        for item in models:
            if not isinstance(item, dict) or item.get("disabled") or not item.get("id"):
                continue
            if item.get("section") not in ("main", "overflow"):
                continue
            model_id = str(item["id"])
            rows.append({"id": model_id, "label": _pretty_claude(model_id),
                         "note": "principale" if item.get("section") == "main" else "",
                         "provider": "claude"})
        if rows:
            return rows
    return []


def codex_models() -> list[dict]:
    """Elenco dei modelli Codex dal catalogo scaricato dal CLI."""
    try:
        data = json.loads(CODEX_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = [{"id": "", "label": "Default del CLI", "note": "", "provider": "codex"}]
    for item in data.get("models") or []:
        if not isinstance(item, dict) or item.get("visibility") not in (None, "list"):
            continue
        slug = str(item.get("slug") or "").strip()
        if not slug:
            continue
        rows.append({"id": slug,
                     "label": str(item.get("display_name") or slug),
                     "note": "", "provider": "codex"})
    return rows


def inventory() -> list[dict]:
    return [
        {"provider": "opencode", "label": "OpenCode", "key": "opencode_model",
         "models": opencode_models()},
        {"provider": "claude", "label": "Claude", "key": "claude_quick_model",
         "models": claude_models()},
        {"provider": "codex", "label": "Codex", "key": "codex_model",
         "models": codex_models()},
    ]


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "json"
    if cmd != "json":
        print("uso: jarvis_models.py json", file=sys.stderr)
        return 2
    print(json.dumps(inventory(), ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))