"""切片留存守卫与 CI 等价 source key 检查的回归测试。

覆盖 2026-12-01/03/05/07 反复出现的根因：本地 out/ 兜底让测试假通过，
40 天留存删掉历史日报仍在引用的切片，CI 才报错。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_source_keys  # noqa: E402
import daily_clauses as dc  # noqa: E402
import slice_guard  # noqa: E402


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8", newline="\n")


def _line(key: str, text: str = "原文") -> str:
    return json.dumps({
        "identity_key": key,
        "content": text,
        "publisher": "alice",
        "canonical_url": f"https://x.com/alice/status/{key.split(':')[-1]}",
        "published_at": "2026-11-03T15:02:31+00:00",
        "metadata": {"account": "alice"},
    }, ensure_ascii=False)


class SourceKeyStrictnessTest(unittest.TestCase):
    def test_generate_fallback_can_be_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data" / "xreader" / "voice").mkdir(parents=True)
            _write_json(root / "out" / "261101.generate.json", {
                "categories": [{"items": [{"key": "x:1", "url": "https://x.com/a/status/1"}]}]
            })
            with_fallback = dc.SourceResolver(["x:1"], root=root)
            strict = dc.SourceResolver(["x:1"], root=root, include_generate=False)
            self.assertTrue(with_fallback.get("x:1")["url"])
            self.assertEqual("", strict.get("x:1")["url"])

    def test_insight_sources_are_included(self) -> None:
        report = {"people": [], "highlights": [], "insights": [
            {"text": "x", "sources": ["x:9"]}], "interactions": []}
        self.assertIn("x:9", dc.issue_keys(report))

    def test_check_reports_per_issue_without_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            slice_dir = root / "data" / "xreader" / "voice"
            slice_dir.mkdir(parents=True)
            (slice_dir / "2026-11-01.jsonl").write_text(_line("x:1") + "\n", encoding="utf-8", newline="\n")
            _write_json(root / "data" / "daily" / "261101" / "report.json", {
                "people": [{"sources": ["x:1", "x:2"]}],
                "highlights": [], "insights": [], "interactions": [],
            })
            _write_json(root / "out" / "261101.generate.json", {
                "categories": [{"items": [{"key": "x:2", "url": "https://x.com/a/status/2"}]}]
            })
            result = check_source_keys.check(root)
            self.assertFalse(result["ok"])
            self.assertEqual(["x:2"], result["unresolved"])
            self.assertEqual({"261101": 1}, result["by_issue"])


class SliceGuardTest(unittest.TestCase):
    def test_protected_files_detects_new_orphan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            voice = root / "data" / "xreader" / "voice"
            voice.mkdir(parents=True)
            old = voice / "2026-10-26.jsonl"
            old.write_text(_line("x:1") + "\n", encoding="utf-8", newline="\n")
            _write_json(root / "data" / "daily" / "261026" / "report.json", {
                "people": [{"sources": ["x:1"]}],
                "highlights": [], "insights": [], "interactions": [],
            })
            self.assertEqual([old], slice_guard.protected_files(root / "data" / "xreader", [old], root))

    def test_already_broken_key_does_not_block_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            voice = root / "data" / "xreader" / "voice"
            voice.mkdir(parents=True)
            old = voice / "2026-10-26.jsonl"
            old.write_text(_line("x:1") + "\n", encoding="utf-8", newline="\n")
            _write_json(root / "data" / "daily" / "261026" / "report.json", {
                "people": [{"sources": ["x:missing"]}],
                "highlights": [], "insights": [], "interactions": [],
            })
            self.assertEqual([], slice_guard.protected_files(root / "data" / "xreader", [old], root))

    def test_merge_referenced_keeps_old_line_when_new_library_lost_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "2026-10-26.jsonl"
            path.write_text(_line("x:1", "旧原文") + "\n" + _line("x:2") + "\n", encoding="utf-8", newline="\n")
            bucket = {_key_from_line(_line("x:2")): ("2026-11-03T15:02:31+00:00", _line("x:2"))}
            merged = slice_guard.merge_referenced(path, bucket, {"x:1"})
            self.assertEqual(2, len(merged))
            self.assertIn("旧原文", merged["x:1"][1])


def _key_from_line(line: str) -> str:
    return json.loads(line)["identity_key"]


if __name__ == "__main__":
    unittest.main()
