"""长图渲染预检：命令构造与「正式报告只读」测试。"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from daily import image  # noqa: E402


class ImageCommandTest(unittest.TestCase):
    def test_measure_only_and_report_snapshot_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest_root = Path(tmp)
            snapshot = dest_root / "snapshot.json"
            snapshot.write_text("{}", encoding="utf-8")
            (dest_root / "261207.webp").write_bytes(b"webp")
            proc = subprocess.CompletedProcess(args=[], returncode=0, stdout="{}", stderr="")
            with mock.patch.object(image, "_node", return_value="node"), \
                 mock.patch.object(image.subprocess, "run", return_value=proc) as run:
                image.render("261207", dest_root=dest_root,
                             report_path=snapshot, measure_only=True)
            cmd = run.call_args.args[0]
            self.assertIn("--measure-only", cmd)
            self.assertIn(f"--report={snapshot.resolve()}", cmd)
            self.assertNotIn(str(ROOT / "data" / "daily" / "261207" / "report.json"), cmd)

    def test_default_render_does_not_pass_report_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "261207.webp").write_bytes(b"webp")
            proc = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
            with mock.patch.object(image, "_node", return_value="node"), \
                 mock.patch.object(image.subprocess, "run", return_value=proc) as run:
                image.render("261207", dest_root=Path(tmp))
            cmd = run.call_args.args[0]
            self.assertFalse(any(a.startswith("--report=") for a in cmd))
            self.assertFalse(any(a.startswith("--measure-only") for a in cmd))


if __name__ == "__main__":
    unittest.main()
