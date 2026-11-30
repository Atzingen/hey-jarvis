"""OpenCode consent bridge/plugin: fail closed unless a Jarvis turn is verified.

    python -m unittest tests.test_opencode_consent -v
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

BIN = Path(__file__).resolve().parent.parent / "bin"
sys.path.insert(0, str(BIN))
import jarvis_consent  # noqa: E402
import jarvis_consent_bridge as bridge  # noqa: E402
import jarvis_consent_mcp  # noqa: E402
import jarvis_sessions  # noqa: E402
from jarvis_routing import ExecutionProfile, RouteRequest  # noqa: E402

PLUGIN = Path(__file__).resolve().parent.parent / "plugins" / "jarvis-consent" / "index.js"


def _run_bridge(event: dict, ctx_file: Path | None = None) -> dict:
    payload = json.dumps(event).encode()
    with patch.object(bridge.sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(payload))), \
            patch.object(bridge.sys, "stdout", io.StringIO()) as output, \
            patch.dict(os.environ, {"JARVIS_CTX": str(ctx_file or "")}, clear=False):
        bridge.main()
    return json.loads(output.getvalue())


class BridgeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.consent_dir = self.root / "consent"
        self.consent_dir.mkdir(mode=0o700)
        patcher = patch.object(jarvis_consent, "CONSENT_DIR", self.consent_dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ctx = self.root / "ctx.json"
        self.ctx.write_text(json.dumps({"call_id": "unit-turn", "question": "q", "lang": "en",
                                        "timeout": 2}))
        self.event = {"action": "shell", "resources": ["echo hi"],
                      "sessionID": "ses_1", "agent": "build", "effect": "ask"}

    def test_no_verified_turn_denies(self) -> None:
        empty = self.root / "missing.json"
        self.assertEqual(_run_bridge(self.event, empty)["effect"], "deny")
        ctx = self.root / "bad.json"
        ctx.write_text(json.dumps({"session_id": "abc"}))
        self.assertEqual(_run_bridge(self.event, ctx)["effect"], "deny")

    def test_existing_allow_rest_grant_skips_the_prompt(self) -> None:
        jarvis_consent.grant_allow_all("unit-turn")
        with patch.object(jarvis_consent, "ask", side_effect=AssertionError("must not ask")):
            self.assertEqual(_run_bridge(self.event, self.ctx)["effect"], "allow")

    def test_approval_from_the_window_is_forwarded(self) -> None:
        with patch.object(jarvis_consent, "ask", return_value="allow") as ask:
            reply = _run_bridge(self.event, self.ctx)
        self.assertEqual(reply["effect"], "allow")
        self.assertEqual(ask.call_args.args[0]["summary"], "shell: echo hi")

    def test_timeout_or_denial_is_forwarded(self) -> None:
        for decision, effect in (("deny", "deny"), ("allow_all", "allow")):
            with self.subTest(decision=decision), patch.object(jarvis_consent, "ask", return_value=decision):
                reply = _run_bridge(self.event, self.ctx)
            self.assertEqual(reply["effect"], effect)
        self.assertTrue(jarvis_consent.has_grant("unit-turn"))  # allow_all only

    def test_oversized_payload_denies(self) -> None:
        with patch.object(jarvis_consent, "ask", side_effect=AssertionError("must not ask")):
            self.assertEqual(_run_bridge({"resources": ["x" * (bridge.MAX_INPUT + 1)]})["effect"], "deny")

    def _native_session(self) -> tuple[Path, jarvis_sessions.SessionRef, Mock]:
        root = self.root / "sessions"
        root.mkdir(mode=0o700)
        request = RouteRequest("r1", "c1", "pergunta", (), self.root)
        profile = ExecutionProfile("agent_default", "agent", "opencode", "", "low", "ask")
        with patch.object(jarvis_sessions, "SESSIONS_DIR", root):
            session = jarvis_sessions.new_session(request, profile, "ses_native")
        with patch.object(jarvis_sessions, "SESSIONS_DIR", root):
            record = jarvis_sessions.read_record(session.id)
            record["requests"]["r1"] = {"state": "submitted", "text_sha256": "digest",
                                        "submitted_at": 1000.0, "turn_id": "turn-1"}
            record["state"] = "running"
            jarvis_sessions.write_record(session.id, record)
            (jarvis_sessions.session_dir(session.id) / "consent.json").write_text(
                json.dumps({"session_id": session.id, "sessions_dir": str(root),
                            "lang": "en", "question": "pergunta"}))
        call_id = session.id + "-turn-1"
        adapter = Mock()
        ctx = self.root / "native-ctx.json"
        ctx.write_text(json.dumps({"session_id": session.id, "sessions_dir": str(root), "lang": "en"}))
        return ctx, session, adapter

    def test_native_turn_is_verified_without_calling_the_server(self) -> None:
        ctx, session, adapter = self._native_session()
        event = self.event | {"sessionID": "ses_native"}
        with (patch.object(jarvis_sessions, "adapter_for", return_value=adapter),
              patch.object(jarvis_consent, "ask", return_value="allow") as ask):
            reply = _run_bridge(event, ctx)
        self.assertEqual(reply["effect"], "allow")
        self.assertEqual(ask.call_args.args[0]["summary"], "shell: echo hi")
        self.assertIsNotNone(ask.call_args.kwargs["should_cancel"])
        adapter.assert_not_called()  # a permission hook cannot call back into OpenCode

    def test_native_permission_from_another_session_is_denied(self) -> None:
        ctx, _, adapter = self._native_session()
        with (patch.object(jarvis_sessions, "adapter_for", return_value=adapter),
              patch.object(jarvis_consent, "ask", side_effect=AssertionError("must not ask"))):
            self.assertEqual(_run_bridge(self.event, ctx)["effect"], "deny")
        adapter.assert_not_called()

    def test_verify_only_binding_does_not_prompt_or_grant(self) -> None:
        ctx, _, adapter = self._native_session()
        event = self.event | {"sessionID": "ses_native", "verifyOnly": True}
        with (patch.object(jarvis_sessions, "adapter_for", return_value=adapter),
              patch.object(jarvis_consent, "ask", side_effect=AssertionError("must not ask")),
              patch.object(jarvis_consent, "has_grant", return_value=True)):
            self.assertEqual(_run_bridge(event, ctx)["effect"], "allow")
        adapter.assert_not_called()

    def test_native_allow_rest_grants_only_after_the_turn_is_verified(self) -> None:
        ctx, session, adapter = self._native_session()
        event = self.event | {"sessionID": "ses_native"}
        with (patch.object(jarvis_sessions, "adapter_for", return_value=adapter),
              patch.object(jarvis_consent, "ask", return_value="allow_all"),
              patch.object(jarvis_consent_mcp, "grant_rest_of_turn") as grant):
            self.assertEqual(_run_bridge(event, ctx)["effect"], "allow")
        args = grant.call_args.args
        self.assertEqual(args[1], session.id + "-turn-1")
        self.assertTrue(args[0]["native"])

    def test_direct_mcp_context_is_bound_to_a_live_local_turn(self) -> None:
        _, session, adapter = self._native_session()
        ctx = self.root / "sessions" / session.id / "consent.json"
        with (patch.dict(os.environ, {"JARVIS_CTX": str(ctx)}),
              patch.object(jarvis_sessions, "adapter_for", return_value=adapter)):
            context = jarvis_consent_mcp.current_context()
            self.assertEqual(context["call_id"], session.id + "-turn-1")
            self.assertEqual(context["question"], "pergunta")
            record = jarvis_sessions.read_record(session.id)
            record["requests"]["r1"]["state"] = "completed"
            jarvis_sessions.write_record(session.id, record)
            self.assertIsNone(jarvis_consent_mcp.current_context())
        adapter.assert_not_called()  # no server callback from the consent process


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PluginHookTest(unittest.TestCase):
    def _hook(self, effect: str, event: dict) -> dict:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        bridge = root / "bridge.py"
        bridge.write_text(
            "import json, os, sys\n"
            "event = json.load(sys.stdin)\n"
            "effect = 'allow' if event.get('verifyOnly') else os.environ['JARVIS_TEST_EFFECT']\n"
            "print(json.dumps({'effect': effect, 'message': 'from bridge'}))\n")
        script = (
            "const plugin = (await import(process.env.JARVIS_TEST_PLUGIN)).default;\n"
            "let hook;\n"
            "await plugin.setup({ options: { bridge: process.argv[1] },\n"
            "  permission: { hook: async (name, cb) => { if (name === 'evaluate') hook = cb; } } });\n"
            "const event = JSON.parse(process.argv[2]);\n"
            "await hook(event);\n"
            "console.log(JSON.stringify({effect: event.effect, message: event.message}));\n"
        )
        env = {**os.environ, "JARVIS_TEST_PLUGIN": str(PLUGIN),
               "JARVIS_TEST_EFFECT": effect, "JARVIS_PYTHON": sys.executable}
        result = subprocess.run(["node", "--input-type=module", "-e", script, str(bridge),
                                 json.dumps(event)], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_consent_tool_is_not_asked_twice(self) -> None:
        event = {"effect": "allow", "action": "jarvis_run", "resources": ["*"]}
        self.assertEqual(self._hook("deny", event)["effect"], "allow")

    def test_other_permissions_follow_the_bridge(self) -> None:
        event = {"effect": "ask", "action": "shell", "resources": ["echo hi"]}
        self.assertEqual(self._hook("allow", event)["effect"], "allow")
        self.assertEqual(self._hook("deny", event)["effect"], "deny")

    def test_a_configured_deny_is_never_lifted(self) -> None:
        event = {"effect": "deny", "action": "shell", "resources": ["rm -rf /"]}
        self.assertEqual(self._hook("allow", event)["effect"], "deny")


if __name__ == "__main__":
    unittest.main()
