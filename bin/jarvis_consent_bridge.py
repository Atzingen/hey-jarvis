#!/usr/bin/python3
"""Decision bridge for the Jarvis OpenCode permission hook.

The hook (plugins/jarvis-consent/index.js) sends one bounded JSON object on
stdin and reads one bounded JSON object on stdout. The bridge never trusts that
object: it verifies an active Jarvis turn from the private context file
(JARVIS_CTX) or, for a native session, from the session record and the
adapter's consent_context(). No verified turn, no grant, no terminal → deny.

    {"effect": "allow"|"deny", "message": "..."}

Only used by OpenCode; the Claude/Codex paths keep their own consent flow.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jarvis_consent  # noqa: E402

MAX_INPUT = 16 * 1024
MAX_CTX = 8 * 1024
MAX_RESOURCES = 20
DENIED = {"effect": "deny", "message": "Jarvis consent: no verified active turn; denied."}
ALLOWED = {"effect": "allow", "message": ""}


def _bounded_json(path: Path, limit: int) -> dict:
    try:
        if path.stat().st_size > limit or path.is_symlink():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _read_event() -> dict:
    raw = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        return {}
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _timeout(context: dict) -> float:
    try:
        value = float(context.get("timeout", jarvis_consent.DEFAULT_TIMEOUT))
    except (TypeError, ValueError):
        return jarvis_consent.DEFAULT_TIMEOUT
    return min(max(value, 1.0), jarvis_consent.DEFAULT_TIMEOUT)


def _native_context(ctx: dict, event: dict | None = None) -> dict | None:
    """Verify both the active Jarvis turn and the originating OpenCode session."""
    try:
        import jarvis_agent_opencode
        import jarvis_sessions
        jarvis_sessions.SESSIONS_DIR = Path(ctx["sessions_dir"])
        session = jarvis_sessions.load_session(str(ctx["session_id"]))
        if session.system_access != "ask":
            return None
        if event is not None and event.get("sessionID") != session.native_id:
            return None
        active = jarvis_agent_opencode.local_consent_context(session)
        if not active.get("call_id"):
            return None
        return ctx | active | {"native": True}
    except Exception:
        return None


def _active_context(ctx: dict, event: dict | None = None) -> dict | None:
    if ctx.get("session_id"):
        return _native_context(ctx, event)
    call_id = str(ctx.get("call_id", ""))
    if not call_id:
        return None
    return {
        "call_id": call_id,
        "question": str(ctx.get("question", "")),
        "lang": str(ctx.get("lang", "en")),
        "timeout": _timeout(ctx),
        "native": False,
    }


def _summary(event: dict) -> str:
    action = str(event.get("action") or "permission")[:120]
    resources = event.get("resources") or []
    if not isinstance(resources, list):
        resources = [resources]
    shown = ", ".join(str(r)[:200] for r in resources[:MAX_RESOURCES])
    return f"{action}: {shown}"[:400]


def _grant_rest(context: dict, call_id: str) -> None:
    if not context.get("native"):
        jarvis_consent.grant_allow_all(call_id)
        return
    try:
        import jarvis_consent_mcp
        jarvis_consent_mcp.grant_rest_of_turn(context, call_id)
    except Exception:
        pass


def main() -> int:
    event = _read_event()
    ctx_path = os.environ.get("JARVIS_CTX", "") or str(event.get("ctx_path", ""))
    ctx = _bounded_json(Path(ctx_path), MAX_CTX) if ctx_path else {}
    context = _active_context(ctx, event)
    if context is None:
        print(json.dumps(DENIED))
        return 0

    if event.get("verifyOnly"):
        # jarvis_run itself performs the user-facing command prompt. The
        # plugin only verifies session/turn ownership here, avoiding a second
        # permission prompt while preventing cross-session grant reuse.
        print(json.dumps(ALLOWED))
        return 0

    call_id = context["call_id"]
    if jarvis_consent.has_grant(call_id):
        print(json.dumps(ALLOWED))
        return 0

    resources = event.get("resources") or []
    if not isinstance(resources, list):
        resources = [resources]
    request = jarvis_consent.new_request(
        "permission", str(event.get("action") or "permission")[:120],
        {"action": str(event.get("action") or "")[:120],
         "resources": [str(r)[:400] for r in resources[:MAX_RESOURCES]]},
        _summary(event), context.get("question", ""), context.get("lang", "en"))

    def cancelled() -> bool:
        if not context.get("native"):
            return False
        current = _native_context(ctx, event)
        return current is None or current.get("call_id") != call_id

    decision = jarvis_consent.ask(request, timeout=_timeout(context),
                                  should_cancel=cancelled if context.get("native") else None)
    if decision == "allow_all":
        _grant_rest(context, call_id)
    if decision.startswith("allow"):
        print(json.dumps(ALLOWED))
    else:
        print(json.dumps({"effect": "deny", "message": "Denied by the user on screen."}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
