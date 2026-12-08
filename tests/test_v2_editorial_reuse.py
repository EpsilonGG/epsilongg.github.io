"""主编输入复用与共享规则路径回归测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from tests.test_v2_pipeline import ISSUE, base_answers, fixture  # noqa: E402
from v2 import base_index, global_editor, refusal, stages  # noqa: E402


class EditorialReuseTest(unittest.TestCase):
    def test_second_build_reuses_same_input_and_rules_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            refusal.preflight(ISSUE, root)
            base_answers(root)
            self.assertTrue(stages.base_gate(ISSUE, root)["ok"])
            first = global_editor.build_input(ISSUE, root)
            path = root / "out" / ISSUE / "v2" / "editorial-input.json"
            mtime = path.stat().st_mtime_ns
            second = global_editor.build_input(ISSUE, root)
            self.assertEqual(first["generated_at"], second["generated_at"])
            self.assertEqual(mtime, path.stat().st_mtime_ns)
            for rel in second["rules"].values():
                self.assertTrue((root / rel).is_file(), rel)
            prompt = global_editor.build_prompt(ISSUE, root)
            self.assertEqual(second["fingerprint"], global_editor._read(
                root / "out" / ISSUE / "v2" / "editorial-input.json")["fingerprint"])
            self.assertIn("publisher", (root / prompt["prompt"]).read_text(encoding="utf-8"))

    def test_sha_ignores_generated_at(self) -> None:
        payload = {"generated_at": "2026-12-08T00:00:00Z", "counts": {"rows": 3}}
        changed = dict(payload, generated_at="2026-12-08T01:00:00Z")
        self.assertEqual(global_editor._sha(payload), global_editor._sha(changed))


if __name__ == "__main__":
    unittest.main()
