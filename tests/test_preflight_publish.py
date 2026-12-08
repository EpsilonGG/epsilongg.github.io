"""发布前预检：验证规则不放松、错误一次列全。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import gplus_publish  # noqa: E402
import preflight_publish  # noqa: E402


def _retweet_line() -> str:
    return json.dumps({
        "item_id": "1",
        "identity_key": "x:1",
        "canonical_url": "https://x.com/viewer/status/1",
        "publisher": "author",
        "published_at": "2026-12-07T00:00:00+09:00",
        "metadata": {"account": "viewer", "author_name": "原作者", "is_retweet": True},
    }, ensure_ascii=False)


class GenericPreflightTest(unittest.TestCase):
    def test_repost_attribution_and_handle_leak_are_reported_together(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            voice = root / "data" / "xreader" / "voice"
            voice.mkdir(parents=True)
            (voice / "2026-12-07.jsonl").write_text(_retweet_line() + "\n", encoding="utf-8", newline="\n")
            report = {
                "issue": {"id": "261207", "status": "confirmed"},
                "description": "找 @someone 聊聊",
                "highlights": [{"text": "没有归因", "sources": ["x:1"]}],
                "insights": [],
                "interactions": [],
                "people": [{"handle": "viewer", "summary": "只看 @someone", "sources": ["x:1"]}],
            }
            errors = preflight_publish.check_generic(report, root=root)
            self.assertTrue(any("repost source needs" in e for e in errors))
            self.assertTrue(any("repost source needs" in e and "summary" in e for e in errors))
            self.assertEqual(2, sum(1 for e in errors if "@handle" in e))


class GplusPreflightTest(unittest.TestCase):
    def test_gplus_reuses_publisher_rules(self) -> None:
        draft = {
            "issue": {"id": "Gplus_021", "status": "confirmed",
                      "window": {"start": "2026-12-07T00:00:00+09:00"}},
            "description": "@someone 的消息",
            "highlights": [{"text": "无归因", "sources": ["x:1"]}],
            "insights": [], "interactions": [],
            "people": [{"handle": "viewer", "summary": "转发了别人", "sources": ["x:1"]}],
            "works": [],
        }
        sources = {"x:1": {
            "item_id": "1", "publisher": "author",
            "metadata": {"account": "viewer", "is_retweet": True},
        }}
        with mock.patch.object(gplus_publish, "load_sources", return_value=sources), \
             mock.patch.object(gplus_publish, "load_author_names", return_value={"author": "原作者"}), \
             mock.patch.object(Path, "read_text", return_value=json.dumps(
                 {"accounts": [{"handle": "viewer"}]})), \
             mock.patch.object(preflight_publish, "ROOT", ROOT):
            errors = preflight_publish.check_gplus(draft)
        self.assertTrue(any("repost source needs" in e for e in errors))
        self.assertTrue(any("must name the original author" in e for e in errors))
        self.assertTrue(any("@handle" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
