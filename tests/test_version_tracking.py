"""版本与哈希追踪回归（2026-11-29）。

`provenance.prompt_version = 1` 硬编码曾是审计 P2：发布物无法回答
「这稿是哪版题面生成的」。这里钉住真实版本与输入指纹必须写进正本。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from daily.apply import _provenance  # noqa: E402

import importlib.util  # noqa: E402

ALIAS = "_weekly_version_tracking"
spec = importlib.util.spec_from_file_location(
    ALIAS, ROOT / "weekly" / "__init__.py",
    submodule_search_locations=[str(ROOT / "weekly")],
)
package = importlib.util.module_from_spec(spec)
sys.modules[ALIAS] = package
spec.loader.exec_module(package)
publish = importlib.import_module(ALIAS + ".publish")  # noqa: E402


class ProvenanceTests(unittest.TestCase):
    def test_real_prompt_version_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "prompt").mkdir()
            (ws / "prompt" / "all.json").write_text(
                json.dumps({"prompt_version": 12, "input_hash": "sha256:abc"}),
                encoding="utf-8")
            (ws / "prompt" / "all.md").write_text("# 题面", encoding="utf-8")
            meta = _provenance(ws, [{"category": "all"}])
            self.assertEqual(12, meta["prompt_version"])
            self.assertEqual(12, meta["versions"]["prompt_version"])
            self.assertEqual("sha256:abc", meta["versions"]["input_hash"])
            self.assertTrue(meta["versions"]["prompt_md_sha256"].startswith("sha256:"))
            self.assertTrue(meta["versions"]["generation_schema_sha256"].startswith("sha256:"))

    def test_missing_prompt_falls_back_to_current_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = _provenance(Path(tmp), [])
            self.assertIsInstance(meta["prompt_version"], int)
            self.assertGreaterEqual(meta["prompt_version"], 12)

    def test_weekly_sha256_helper(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.json"
            p.write_text("{}", encoding="utf-8")
            digest = publish._sha256(p)
            self.assertTrue(digest.startswith("sha256:"))
            self.assertEqual(digest, publish._sha256(p))
            self.assertEqual("", publish._sha256(Path(tmp) / "missing.json"))


if __name__ == "__main__":
    unittest.main()
