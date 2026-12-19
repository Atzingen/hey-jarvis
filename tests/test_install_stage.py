from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "install.sh"


def snapshot(directory: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            rel = path.relative_to(directory).as_posix()
            files[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


class InstallStageTest(unittest.TestCase):
    def cached_tmp(self) -> tempfile.TemporaryDirectory:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        base.mkdir(parents=True, exist_ok=True)
        return tempfile.TemporaryDirectory(prefix="hey-er0s-test-", dir=base)

    def test_syntax(self) -> None:
        result = subprocess.run(["bash", "-n", str(INSTALL)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_stage_twice_same_tree(self) -> None:
        with self.cached_tmp() as tmp:
            stage = Path(tmp) / "stage"
            cmd = ["bash", str(INSTALL), "--stage", str(stage)]
            first = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(first.returncode, 0, first.stderr)
            before = snapshot(stage)
            self.assertIn("bin/jarvis", before)
            self.assertIn("share/jarvis/app/qs/PanelContent.qml", before)

            second = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(second.returncode, 0, second.stderr)
            after = snapshot(stage)
            self.assertEqual(before, after, "second --stage changed the staged tree")

            staged_panel = stage / "share/jarvis/app/qs/PanelContent.qml"
            self.assertEqual(staged_panel.read_bytes(), (ROOT / "app/qs/PanelContent.qml").read_bytes())

    def test_unknown_flag_rejected(self) -> None:
        result = subprocess.run(["bash", str(INSTALL), "--nope"], capture_output=True, text=True, cwd=ROOT)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
