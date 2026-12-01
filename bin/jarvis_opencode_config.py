#!/usr/bin/python3
"""Restricted OpenCode configuration for Jarvis (OpenCode 2.4.3+).

Unlike Claude Code and Codex, `opencode run` has no `--restricted` or
`--ignore-user-config`. Isolation is therefore built from a private
`OPENCODE_CONFIG_DIR` (0700) holding one generated `opencode.json` (0600):

* every tool permission is denied except the single consent tool in `ask`;
* hard policies deny MCP servers, skills, plugins and tool checks, with narrow
  exceptions for Jarvis's own consent MCP/plugin/tool;
* no user, project, system or Console config is loaded — verified by asking
  OpenCode itself (`debug config`) which sources it sees, and refusing if any
  source is outside the generated directory.

`full` mode never calls this module: it uses the user's own OpenCode setup.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

MIN_VERSION = (2, 4, 3)
REQUIRED_RUN_FLAGS = ("--format", "--model", "--session", "--standalone")
CONSENT_MCP = Path(__file__).resolve().parent / "jarvis_consent_mcp.py"
CONSENT_BRIDGE = Path(__file__).resolve().parent / "jarvis_consent_bridge.py"
VERSION_RE = re.compile(r"^opencode v?(\d+(?:\.\d+)*)\b", re.IGNORECASE)


class ConfigError(Exception):
    """The restricted configuration cannot be built or verified."""


def _run(args: list[str], env: dict[str, str] | None = None, cwd: Path | None = None,
         timeout: float = 20) -> str:
    """Help/version/config output via a file, never a pipe that may be cut short."""
    with tempfile.TemporaryFile(mode="w+") as output:
        subprocess.run(args, stdout=output, stderr=subprocess.DEVNULL,
                       timeout=timeout, env=env, cwd=str(cwd) if cwd else None,
                       check=False)
        output.seek(0)
        return output.read()


def version() -> tuple[int, ...] | None:
    try:
        match = VERSION_RE.match(_run(["opencode", "--version"]).strip())
    except (OSError, subprocess.SubprocessError):
        return None
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


def flags_available() -> bool:
    try:
        help_text = _run(["opencode", "run", "--help"])
    except (OSError, subprocess.SubprocessError):
        return False
    return all(flag in help_text for flag in REQUIRED_RUN_FLAGS)


def plugin_dir() -> Path | None:
    """Jarvis's local consent plugin, in a checkout or in an installed tree."""
    here = Path(__file__).resolve().parent
    candidates = (
        here.parent / "plugins" / "jarvis-consent",          # source checkout
        here.parent / "share" / "jarvis" / "plugins" / "jarvis-consent",  # installed
    )
    for candidate in candidates:
        if (candidate / "index.js").is_file() and CONSENT_BRIDGE.is_file():
            return candidate.resolve()
    return None


def _strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments without touching URLs inside strings."""
    out: list[str] = []
    i = 0
    in_string = False
    escaped = False
    while i < len(text):
        char = text[i]
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            i += 1
        elif char == '"':
            in_string = True
            out.append(char)
            i += 1
        elif text.startswith("//", i):
            i += 2
            while i < len(text) and text[i] not in "\r\n":
                i += 1
        elif text.startswith("/*", i):
            i += 2
            while i + 1 < len(text) and not text.startswith("*/", i):
                i += 1
            i += 2
        else:
            out.append(char)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def configured_model() -> str:
    """Only copy `model` from the user's global config; never its tools/plugins."""
    for name in ("opencode.jsonc", "opencode.json"):
        path = Path.home() / ".config" / "opencode" / name
        try:
            data = json.loads(_strip_jsonc(path.read_text(encoding="utf-8", errors="replace")))
        except (OSError, ValueError):
            continue
        value = data.get("model") if isinstance(data, dict) else None
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def build_config(access: str, model: str = "", ctx_file: Path | None = None,
                 consent_mcp: Path = CONSENT_MCP,
                 instructions: Sequence[str] = ()) -> dict:
    """The exact document written for `ask` / `off` (never for `full`)."""
    if access not in ("ask", "off"):
        raise ConfigError(f"no restricted config for {access!r}")
    chosen = model.strip() or configured_model()
    config: dict = {
        "$schema": "https://opencode.ai/config.json",
        "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
        "policies": [
            {"action": "mcp.use", "resource": "*", "effect": "deny"},
            {"action": "skill.use", "resource": "*", "effect": "deny"},
            {"action": "plugin.use", "resource": "*", "effect": "deny"},
            {"action": "tool.use", "resource": "*", "effect": "deny"},
        ],
    }
    if chosen:
        config["model"] = chosen
    if instructions:
        config["instructions"] = [str(path) for path in instructions]
    if access == "ask":
        plugin = plugin_dir()
        if plugin is None:
            raise ConfigError("consent plugin not installed")
        config["permissions"].append({"action": "jarvis_run", "resource": "*", "effect": "allow"})
        config["policies"].extend((
            {"action": "mcp.use", "resource": "jarvis", "effect": "allow"},
            {"action": "plugin.use", "resource": str(plugin), "effect": "allow"},
            {"action": "tool.use", "resource": "jarvis_run:*", "effect": "allow"},
        ))
        config["mcp"] = {"servers": {"jarvis": {
            "type": "local",
            "command": ["python3", str(consent_mcp)],
            "environment": {"JARVIS_CTX": str(ctx_file) if ctx_file else ""},
            "codemode": False,
        }}}
        config["plugins"] = [{
            "package": str(plugin),
            "options": {"bridge": str(CONSENT_BRIDGE)},
        }]
    return config


def write_config(directory: Path, access: str, model: str = "",
                 ctx_file: Path | None = None,
                 consent_mcp: Path = CONSENT_MCP,
                 instructions: Sequence[str] = ()) -> Path:
    """Write the 0700/0600 config directory; return the config file path."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    path = directory / "opencode.json"
    content = json.dumps(build_config(access, model, ctx_file, consent_mcp, instructions),
                         ensure_ascii=False) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w") as output:
            output.write(content)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    os.chmod(path, 0o600)
    return path


def config_shape_ok(path: Path, access: str) -> bool:
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        perms = config["permissions"]
        policies = config["policies"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if not perms or perms[0] != {"action": "*", "resource": "*", "effect": "deny"}:
        return False
    rules = {(p.get("action"), p.get("resource"), p.get("effect")) for p in policies
             if isinstance(p, dict)}
    required = {
        ("mcp.use", "*", "deny"), ("skill.use", "*", "deny"),
        ("plugin.use", "*", "deny"), ("tool.use", "*", "deny"),
    }
    if not required <= rules:
        return False
    servers = ((config.get("mcp") or {}).get("servers") or {})
    plugins = config.get("plugins") or []
    if access == "ask":
        plugin_ok = any(isinstance(p, dict) and p.get("package") and
                        (p.get("options") or {}).get("bridge") for p in plugins)
        return (bool(servers.get("jarvis")) and plugin_ok
                and ("jarvis_run", "*", "allow") in
                {(p.get("action"), p.get("resource"), p.get("effect")) for p in perms
                 if isinstance(p, dict)})
    return not servers and not plugins


def sources_private_data(data: object, directory: Path) -> bool:
    """Validate the config sources OpenCode itself reports (CLI or HTTP API)."""
    if not isinstance(data, list) or not data:
        return False
    root = directory.resolve()
    expected = root / "opencode.json"
    documents = 0
    for source in data:
        if not isinstance(source, dict):
            return False
        kind, path = source.get("type"), source.get("path")
        if not isinstance(path, str) or not path:
            return False
        try:
            resolved = Path(path).resolve()
        except OSError:
            return False
        if root not in resolved.parents and resolved != root:
            return False
        if kind == "document":
            documents += 1
            if resolved != expected:
                return False
        elif kind != "directory":
            return False
    return documents == 1


def sources_private(directory: Path, env: dict[str, str] | None = None) -> bool:
    """Ask OpenCode which config sources it sees; nothing outside our directory
    is allowed (system/global/Console policies could lift our denials)."""
    environ = {k: v for k, v in (env or os.environ).items()
               if k not in ("JEV_API_KEY", "CLAUDECODE")}
    environ["OPENCODE_CONFIG_DIR"] = str(directory)
    environ["OPENCODE_DISABLE_PROJECT_CONFIG"] = "1"
    environ["OPENCODE_DISABLE_CLAUDE_CODE"] = "1"
    environ["OPENCODE_DISABLE_CLAUDE_CODE_PROMPT"] = "1"
    environ.pop("OPENCODE_CONFIG", None)
    environ.pop("OPENCODE_CONFIG_CONTENT", None)
    try:
        data = json.loads(_run(["opencode", "debug", "config", "--standalone"],
                               env=environ, cwd=directory))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return sources_private_data(data, directory)


def safe_mode_available(access: str, model: str = "") -> bool:
    """Fail closed: version, flags, plugin and effective config sources."""
    if access not in ("ask", "off") or access == "ask" and plugin_dir() is None:
        return False
    found = version()
    if found is None or found < MIN_VERSION or not flags_available():
        return False
    try:
        with tempfile.TemporaryDirectory(prefix="jarvis-opencode-check-") as folder:
            directory = Path(folder)
            path = write_config(directory, access, model)
            return config_shape_ok(path, access) and sources_private(directory)
    except (OSError, ConfigError, subprocess.SubprocessError):
        return False
