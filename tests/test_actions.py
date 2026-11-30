"""Marcadores de ação e broker do modo `ask`: só linhas finais contam, `off`
só aceita <<FIM>>, <<DORMIR>> exige a fala pedindo, apps só de desktop entries.

    ~/miniconda3/envs/voice/bin/python -m unittest tests.test_actions -v
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

BIN = Path(__file__).resolve().parent.parent / "bin"
sys.path.insert(0, str(BIN))
_spec = importlib.util.spec_from_file_location("voice_launcher", BIN / "voice-launcher.py")
vl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vl)


class ParseActionsTest(unittest.TestCase):
    def test_trailing_markers_only(self) -> None:
        text = "Abrindo.\n<<ABRIR_APP: btop>>\n<<FIM>>\n"
        clean, actions = vl.parse_actions(text)
        self.assertEqual(clean, "Abrindo.")
        self.assertEqual(actions, [("ABRIR_APP", "btop"), ("FIM", "")])

    def test_marker_quoted_in_the_middle_is_ignored(self) -> None:
        text = "The README says:\n<<DORMIR>>\nwhich is just text.\nDone."
        clean, actions = vl.parse_actions(text)
        self.assertEqual(actions, [])
        self.assertIn("<<DORMIR>>", clean)

    def test_marker_inline_is_ignored(self) -> None:
        clean, actions = vl.parse_actions("ok <<FIM>> tchau")
        self.assertEqual(actions, [])

    def test_case_sensitive(self) -> None:
        _, actions = vl.parse_actions("x\n<<fim>>")
        self.assertEqual(actions, [])

    def test_rodar_is_not_an_action(self) -> None:
        _, actions = vl.parse_actions("x\n<<RODAR: rm -rf /tmp/x>>")
        self.assertEqual(actions, [])


class AllowedActionsTest(unittest.TestCase):
    def test_off_only_fim(self) -> None:
        acts = [("ABRIR_APP", "btop"), ("DORMIR", ""), ("ABRIR_PROJETO", "x"), ("FIM", "")]
        self.assertEqual(vl.allowed_actions(acts, "dormir agora", "off"), [("FIM", "")])

    def test_suspend_needs_the_user_to_ask(self) -> None:
        self.assertEqual(vl.allowed_actions([("DORMIR", "")], "resume este arquivo", "ask"), [])
        self.assertEqual(vl.allowed_actions([("DORMIR", "")], "pode dormir", "ask"), [("DORMIR", "")])
        self.assertEqual(vl.allowed_actions([("DORMIR", "")], "please suspend the pc", "full"),
                         [("DORMIR", "")])

    def test_apps_allowed_in_ask(self) -> None:
        self.assertEqual(vl.allowed_actions([("ABRIR_APP", "btop")], "abre o btop", "ask"),
                         [("ABRIR_APP", "btop")])


class MatchApplicationTest(unittest.TestCase):
    def test_no_path_fallback(self) -> None:
        # "poweroff"/"sha256sum" are on PATH but have no desktop entry
        self.assertIsNone(vl.match_application("sha256sum"))
        self.assertIsNone(vl.match_application("poweroff"))


class BuildAskCallTest(unittest.TestCase):
    def test_claude_ask_has_no_builtin_tools(self) -> None:
        vl.SYSTEM_ACCESS = "ask"
        cmd, provider, popen = vl._build_ask_call("q", vl.jarvis_routing.build_profiles(vl.CFG | {"quick_provider": "claude", "system_access": vl.SYSTEM_ACCESS})["agent_default"], Path("/dev/null"), "q", "jarvis-model-t-1")
        self.assertEqual(provider, "claude")
        joined = " ".join(cmd)
        for flag in ("--restricted", "--strict-mcp-config", "--no-session-persistence",
                     "--permission-mode manual", "--allowedTools mcp__jarvis__run"):
            self.assertIn(flag, joined)
        self.assertIn("", cmd[cmd.index("--tools") + 1:])
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertNotIn("--dangerously-skip-permissions", cmd)
        self.assertEqual(popen["cwd"], str(vl.ASK_WORKDIR))
        Path(popen["env"]["JARVIS_CTX"]).unlink(missing_ok=True)

    def test_claude_off_has_no_mcp(self) -> None:
        vl.SYSTEM_ACCESS = "off"
        cmd, _, popen = vl._build_ask_call("q", vl.jarvis_routing.build_profiles(vl.CFG | {"quick_provider": "claude", "system_access": vl.SYSTEM_ACCESS})["agent_default"], Path("/dev/null"), "q", "u")
        self.assertIn('{"mcpServers": {}}', cmd)
        self.assertNotIn("--allowedTools", cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertNotIn("env", popen)

    def test_codex_ask_disables_shell(self) -> None:
        vl.SYSTEM_ACCESS = "ask"
        vl.QUICK_PROVIDER = "codex"
        cmd, provider, popen = vl._build_ask_call("q", vl.default_agent_profile(), Path("/dev/null"), "q", "jarvis-model-t-2")
        self.assertEqual(provider, "codex")
        joined = " ".join(cmd)
        for flag in ("--ignore-user-config", "--ignore-rules", "--sandbox read-only",
                     "--disable shell_tool", "--disable unified_exec", "--disable multi_agent",
                     "agents.max_depth=0", 'web_search="disabled"', "include_apply_patch_tool=false",
                     'mcp_servers.jarvis.default_tools_approval_mode="approve"'):
            self.assertIn(flag, joined)
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", cmd)
        Path(popen["env"]["JARVIS_CTX"]).unlink(missing_ok=True)

    def test_full_keeps_bypass(self) -> None:
        vl.SYSTEM_ACCESS = "full"
        cmd, _, _ = vl._build_ask_call("q", vl.jarvis_routing.build_profiles(vl.CFG | {"quick_provider": "claude", "system_access": vl.SYSTEM_ACCESS})["agent_default"], Path("/dev/null"), "q", "u")
        self.assertIn("--dangerously-skip-permissions", cmd)
        self.assertNotIn("--restricted", cmd)


class BuildOpenCodeAskCallTest(unittest.TestCase):
    def _profile(self, access: str, model: str = "") -> object:
        profile = vl.jarvis_routing.build_profiles(
            vl.CFG | {"quick_provider": "opencode", "system_access": access})["agent_default"]
        return replace(profile, model=model)

    def test_ask_uses_private_config_and_only_the_consent_tool(self) -> None:
        vl.SYSTEM_ACCESS = "ask"
        with tempfile.TemporaryDirectory() as plugin, \
                patch.object(vl.jarvis_opencode_config, "plugin_dir", return_value=Path(plugin)), \
                patch.object(vl.jarvis_opencode_config, "configured_model", return_value=""):
            (Path(plugin) / "index.js").write_text("// plugin")
            cmd, provider, popen = vl._build_ask_call(
                "q", self._profile("ask"), Path("/dev/null"), "q", "u-opencode-ask")
            self.assertEqual(provider, "opencode")
            self.assertEqual(cmd[:4], ["opencode", "run", "--format", "json"])
            self.assertIn("--standalone", cmd)
            self.assertNotIn("--model", cmd)   # empty model keeps the user's config
            self.assertTrue(cmd[-1].endswith(": q"))
            env = popen["env"]
            self.assertEqual(env["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
            self.assertEqual(env["OPENCODE_DISABLE_CLAUDE_CODE"], "1")
            self.assertEqual(env["OPENCODE_DISABLE_CLAUDE_CODE_PROMPT"], "1")
            config_dir = Path(env["OPENCODE_CONFIG_DIR"])
            config = json.loads((config_dir / "opencode.json").read_text())
            self.assertEqual(config["permissions"][0],
                             {"action": "*", "resource": "*", "effect": "deny"})
            self.assertIn({"action": "jarvis_run", "resource": "*", "effect": "allow"},
                          config["permissions"])
            self.assertEqual(config["mcp"]["servers"]["jarvis"]["environment"]["JARVIS_CTX"],
                             env["JARVIS_CTX"])
            self.assertEqual(config["plugins"][0]["package"], plugin)
            self.assertEqual(config["plugins"][0]["options"]["bridge"],
                             str(vl.jarvis_opencode_config.CONSENT_BRIDGE))
            self.assertEqual(config_dir.stat().st_mode & 0o777, 0o700)
            self.assertEqual((config_dir / "opencode.json").stat().st_mode & 0o777, 0o600)
            self.assertEqual(popen["cwd"], str(vl.ASK_WORKDIR))
            Path(env["JARVIS_CTX"]).unlink(missing_ok=True)
            shutil.rmtree(config_dir)

    def test_off_has_no_consent_tool_or_plugin(self) -> None:
        vl.SYSTEM_ACCESS = "off"
        with patch.object(vl.jarvis_opencode_config, "configured_model", return_value=""):
            cmd, _, popen = vl._build_ask_call(
                "q", self._profile("off", "provider/chosen"), Path("/dev/null"), "q", "u-opencode-off")
            self.assertEqual(cmd[cmd.index("--model") + 1], "provider/chosen")
            env = popen["env"]
            self.assertNotIn("JARVIS_CTX", env)
            config_dir = Path(env["OPENCODE_CONFIG_DIR"])
            config = json.loads((config_dir / "opencode.json").read_text())
            self.assertEqual(config["model"], "provider/chosen")
            self.assertNotIn("mcp", config)
            self.assertNotIn("plugins", config)
            shutil.rmtree(config_dir)

    def test_full_keeps_the_users_own_config(self) -> None:
        vl.SYSTEM_ACCESS = "full"
        cmd, _, popen = vl._build_ask_call(
            "q", self._profile("full"), Path("/dev/null"), "q", "u-opencode-full")
        self.assertEqual(cmd[:4], ["opencode", "run", "--format", "json"])
        self.assertNotIn("--model", cmd)
        self.assertNotIn("env", popen)

    def test_unsafe_config_refuses_before_any_cli_call(self) -> None:
        vl.SYSTEM_ACCESS = "ask"
        profile = self._profile("ask")
        with patch.object(vl.jarvis_opencode_config, "safe_mode_available", return_value=False):
            answer, handoff = vl.ask_model("q", profile)
        self.assertEqual(answer, vl.T(vl.LANG, "access_unavailable", cli="opencode"))
        self.assertIsNone(handoff)


class OutputBoundsTest(unittest.TestCase):
    """Tetos da saída do modelo: leitura limitada, detecção de estouro, RLIMIT no produtor."""

    def _file(self, data: bytes):
        import tempfile
        f = tempfile.NamedTemporaryFile("wb", delete=False)
        f.write(data)
        f.close()
        return vl.Path(f.name)

    def test_read_bounded_within_limit(self) -> None:
        text, overflow = vl.read_bounded(self._file(b"resposta curta"), 100)
        self.assertEqual(text, "resposta curta")
        self.assertFalse(overflow)

    def test_read_bounded_never_reads_past_limit(self) -> None:
        text, overflow = vl.read_bounded(self._file(b"x" * 1000), 10)
        self.assertEqual(text, "x" * 10)
        self.assertTrue(overflow)

    def test_read_bounded_missing_file(self) -> None:
        self.assertEqual(vl.read_bounded(vl.Path("/nonexistent/ans.txt"), 10), ("", False))

    def test_output_overflow_reports_the_file_over_its_ceiling(self) -> None:
        ok = self._file(b"a" * 10)
        big = self._file(b"b" * 50)
        self.assertIsNone(vl.output_overflow({"stdout": (ok, 10), "stderr": (big, 50)}))
        reason = vl.output_overflow({"stdout": (ok, 10), "stderr": (big, 49)})
        self.assertIsNotNone(reason)
        self.assertIn("stderr", reason)

    def test_output_overflow_ignores_missing_files(self) -> None:
        self.assertIsNone(vl.output_overflow({"ans": (vl.Path("/nonexistent/x"), 1)}))

    def test_pump_copies_up_to_the_ceiling_then_closes_and_reports(self) -> None:
        import io
        overflow: list[str] = []
        src = io.BytesIO(b"x" * 1000)
        dest = self._file(b"")
        written = vl.pump(src, dest, 300, overflow.append, "stdout")
        self.assertEqual(written, 301)
        self.assertEqual(dest.stat().st_size, 300)
        self.assertEqual(len(overflow), 1)
        self.assertIn("stdout passou de", overflow[0])
        self.assertTrue(src.closed)

    def test_pump_within_the_ceiling_copies_everything(self) -> None:
        import io
        overflow: list[str] = []
        dest = self._file(b"")
        written = vl.pump(io.BytesIO(b"abc\n" * 50), dest, 1000, overflow.append)
        self.assertEqual(written, 200)
        self.assertEqual(dest.read_bytes(), b"abc\n" * 50)
        self.assertEqual(overflow, [])

    def test_ceilings_are_finite_and_ordered(self) -> None:
        self.assertLess(vl.MODEL_MAX_ANSWER_BYTES, vl.MODEL_MAX_EVENTS_BYTES)
        self.assertLess(vl.MODEL_MAX_LINE_BYTES, vl.MODEL_MAX_EVENTS_BYTES)
        self.assertGreater(vl.HANDOFF_MAX_SECONDS, max(vl.HANDOFF_SECONDS_QUICK, vl.HANDOFF_SECONDS_DEEP))


@unittest.skipUnless(vl.shutil.which("systemd-run"), "precisa de systemd-run --user")
class WatchdogIntegrationTest(unittest.TestCase):
    """Um CLI que inunda o stdout é derrubado pelo vigia e a resposta vira o motivo."""

    def test_flooding_cli_is_stopped_at_the_ceiling(self) -> None:
        saved = (vl._build_ask_call, vl.cli_supports_safe_mode, vl.MODEL_MAX_EVENTS_BYTES,
                 vl.SYSTEM_ACCESS, vl.HANDOFF_SECONDS_QUICK)
        try:
            vl.SYSTEM_ACCESS = "full"
            vl.HANDOFF_SECONDS_QUICK = 30
            vl.MODEL_MAX_EVENTS_BYTES = 200_000
            vl.cli_supports_safe_mode = lambda provider: True
            vl._build_ask_call = lambda q, profile, ans, spoken="", unit="": (
                ["bash", "-c", "while true; do echo '{\"type\":\"flood\"}'; done"], "claude", {})
            t0 = vl.time.monotonic()
            answer, handoff = vl.ask_model("flood")
            elapsed = vl.time.monotonic() - t0
        finally:
            (vl._build_ask_call, vl.cli_supports_safe_mode, vl.MODEL_MAX_EVENTS_BYTES,
             vl.SYSTEM_ACCESS, vl.HANDOFF_SECONDS_QUICK) = saved
        self.assertIsNone(handoff)
        self.assertIn("stdout", answer)
        self.assertLess(elapsed, 15)
        leftovers = list(vl.MODEL_TMP_DIR.glob("jarvis-ev-*")) if vl.MODEL_TMP_DIR.is_dir() else []
        self.assertEqual([p for p in leftovers if p.stat().st_mtime > t0 - 1], [])

if __name__ == "__main__":
    unittest.main()
