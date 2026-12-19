from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JARVIS = ROOT / "bin" / "jarvis"


class HistoryCommandTest(unittest.TestCase):
    def cached_tmp(self) -> tempfile.TemporaryDirectory:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        base.mkdir(parents=True, exist_ok=True)
        return tempfile.TemporaryDirectory(prefix="hey-er0s-history-", dir=base)

    def run_history(self, runtime: Path, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "XDG_RUNTIME_DIR": str(runtime)}
        return subprocess.run(["bash", str(JARVIS), "history", *args],
                              capture_output=True, text=True, env=env)

    def test_prints_last_exchanges_as_json_lines(self) -> None:
        with self.cached_tmp() as tmp:
            runtime = Path(tmp)
            state = {
                "phase": "closed",
                "exchanges": [
                    {"q": "uno", "a": "primo", "label": "x"},
                    {"q": "due", "a": "secondo", "label": "x"},
                    {"q": "tre", "a": "terzo\nseconda riga", "label": "x"},
                ],
            }
            (runtime / "jarvis-state.json").write_text(json.dumps(state), encoding="utf-8")
            result = self.run_history(runtime, "2")
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
            self.assertEqual(lines, [
                {"q": "due", "a": "secondo"},
                {"q": "tre", "a": "terzo\nseconda riga"},
            ])

    def test_missing_state_is_silent(self) -> None:
        with self.cached_tmp() as tmp:
            result = self.run_history(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "")

    def test_bad_limit_falls_back_to_two(self) -> None:
        with self.cached_tmp() as tmp:
            runtime = Path(tmp)
            state = {"exchanges": [{"q": "a", "a": "1"}, {"q": "b", "a": "2"}, {"q": "c", "a": "3"}]}
            (runtime / "jarvis-state.json").write_text(json.dumps(state), encoding="utf-8")
            result = self.run_history(runtime, "oops")
            lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
            self.assertEqual([item["q"] for item in lines], ["b", "c"])


if __name__ == "__main__":
    unittest.main()
