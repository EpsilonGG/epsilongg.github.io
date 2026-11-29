"""修订期号 vol_XXX_N 回归（2026-11-29）。

保留修订后缀的格式/显示/续号能力备用；2026-11-29 的 vol_003_1 试用结束后
已并入正式 vol_003 并下线。目录名仍是 vol_XXX_N（站点按目录名校验），
页面上显示 vol.003.1。
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIAS = "_weekly_root_revision_issue"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, ROOT / "weekly" / "__init__.py",
        submodule_search_locations=[str(ROOT / "weekly")],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

publish = importlib.import_module(ALIAS + ".publish")
config = importlib.import_module(ALIAS + ".config")


class RevisionIssueTests(unittest.TestCase):
    def test_issue_pattern_accepts_revision_and_rejects_dot(self):
        for good in ("vol_001", "vol_003", "vol_003_1", "vol_012_2"):
            with self.subTest(good=good):
                self.assertTrue(publish.ISSUE_RE.match(good), good)
        for bad in ("vol_003.1", "vol_abc", "003_1", "vol_3_1_2"):
            with self.subTest(bad=bad):
                self.assertIsNone(publish.ISSUE_RE.match(bad), bad)

    def test_title_shows_revision_number(self):
        self.assertEqual("vol_003", publish.issue_title("vol_003"))
        self.assertEqual("vol.003.1", publish.issue_title("vol_003_1"))
        self.assertEqual("vol.012.2", publish.issue_title("vol_012_2"))

    def test_revision_does_not_bump_next_issue_number(self):
        original = publish.PUBLISH_DIR
        try:
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                for issue in ("vol_003", "vol_003_1"):
                    d = base / issue
                    d.mkdir()
                    (d / "report.json").write_text("{}", encoding="utf-8")
                publish.PUBLISH_DIR = base
                # 修订版不占主号：下一期仍是 004，不会跳到 005。
                self.assertEqual("vol_004", publish.next_issue_id(
                    {"issue_prefix": "vol_", "issue_width": 3}))
                # 修订版已发布后，它自己是上一期。
                self.assertEqual("vol_003_1", publish.previous_issue_id())

            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                d = base / "vol_003"
                d.mkdir()
                (d / "report.json").write_text("{}", encoding="utf-8")
                publish.PUBLISH_DIR = base
                # 发 vol_003_1 之前，上一期正是 vol_003（build_report 在写盘前取 previous）。
                self.assertEqual("vol_003", publish.previous_issue_id())
        finally:
            publish.PUBLISH_DIR = original

    def test_site_pattern_matches_publish_pattern(self):
        ts = (ROOT / "src" / "lib" / "weekly.ts").read_text(encoding="utf-8")
        self.assertIn(r"/^vol_\d{3,}(?:_\d+)?$/", ts)
        checker = (ROOT / "scripts" / "check_weekly_publish.py").read_text(encoding="utf-8")
        self.assertIn(r"^vol_(\d{3,})(?:_(\d+))?$", checker)


if __name__ == "__main__":
    unittest.main()
