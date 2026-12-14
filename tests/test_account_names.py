"""显示名归一化与裸 handle 治理的回归测试（2026-12-08）。

对应 261207-gp 的三类缺陷：
1. `kisaragiyu` 写成 handle，应为名单显示名 `如月 ゆう`；
2. `泉彩　SAI　IZUMI` 未去罗马字别名，应为 `泉彩`；
3. `ac______` 裸 handle 混进人点与详细栏，且 publisher 漏检。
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

import account_names  # noqa: E402
import gplus_publish  # noqa: E402
from v2 import assemble, base_index, prompts  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_cjk_alias_is_stripped(self) -> None:
        self.assertEqual("泉彩", account_names.normalize_display_name("泉彩　SAI　IZUMI"))
        self.assertEqual("泉彩", account_names.normalize_display_name("泉彩@C109日曜日"))
        self.assertEqual("如月 ゆう", account_names.normalize_display_name("如月 ゆう"))
        self.assertEqual("七拡ベア子", account_names.normalize_display_name(
            "🌹七拡ベア子(ななかくべあこ)🦋"))
        self.assertEqual("まさん", account_names.normalize_display_name("まさん masanlive"))

    def test_romaji_only_names_survive(self) -> None:
        for value in ("YURiKA", "47NEWS", "norio", "Kizuna AI", "AirVelocity"):
            self.assertEqual(value, account_names.normalize_display_name(value), value)

    def test_non_names_are_rejected(self) -> None:
        for value in ("RT @Muvluv_DMS (by @Muvluv_Official)", "Pinned",
                      "@kisaragiyu", "https://x.com/a", ""):
            self.assertEqual("", account_names.normalize_display_name(value), value)

    def test_idempotent(self) -> None:
        values = ["泉彩　SAI　IZUMI", "泉彩@C109日曜日", "🌹七拡ベア子(かな)🦋",
                  "Kizuna AI / キズナアイ", "如月 ゆう", "YURiKA"]
        for value in values:
            once = account_names.normalize_display_name(value)
            self.assertEqual(once, account_names.normalize_display_name(once), value)


class ResolveTests(unittest.TestCase):
    def test_roster_wins_over_author_cache(self) -> None:
        self.assertEqual("如月 ゆう", account_names.display_for("kisaragiyu", "gplus"))
        self.assertEqual("泉彩", account_names.display_for("ac______", "gplus"))

    def test_rewrite_fixes_the_1207_example(self) -> None:
        text = (
            "kisaragiyu 转发了 泉彩　SAI　IZUMI 的消息，内容是大神ミオ8周年纪念商品"
            "橡胶垫受理期12月7日21时至2027年1月12日18时，ac______绘制插图。"
        )
        result = account_names.rewrite_prose(text, "gplus")
        self.assertIn("如月 ゆう 转发了 泉彩 的消息", result)
        self.assertNotIn("kisaragiyu", result)
        self.assertNotIn("SAI", result)
        self.assertNotIn("ac______", result)

    def test_urls_and_at_mentions_are_untouched(self) -> None:
        text = "见 https://x.com/kisaragiyu/status/1 与 @kisaragiyu"
        self.assertEqual(text, account_names.rewrite_prose(text, "gplus"))

    def test_software_name_is_not_a_handle(self) -> None:
        self.assertEqual("SAI2昨日更新", account_names.rewrite_prose("SAI2昨日更新", "gplus"))

    def test_comic_market_tag_is_not_rewritten_to_single_letter(self) -> None:
        # data/gplus-author-names.json 有 c109 -> C；C109 同时是漫展届次，
        # 不能把正文里的「C109周四」改成「C周四」（261213 出稿事故）。
        text = "C109周四东7 V-34a展出，C109次日南o-20b售卖。"
        self.assertEqual(text, account_names.rewrite_prose(text, "voice"))


class PublisherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sources = {
            "x:1": {
                "item_id": "1", "publisher": "ac______",
                "metadata": {"account": "kisaragiyu", "is_retweet": True},
            },
            "x:2": {
                "item_id": "2", "publisher": "kisaragiyu",
                "metadata": {"account": "kisaragiyu", "is_retweet": False},
            },
        }
        self.report = {
            "issue": {"id": "Gplus_999", "window": {"start": "2026-12-07T00:00:00+09:00"},
                      "status": "confirmed"},
            "description": "",
            "highlights": [{"text": "kisaragiyu 转发了 ac______ 的消息，内容是某商品。",
                            "sources": ["x:1"]}],
            "insights": [], "interactions": [], "works": [],
            "people": [{"handle": "kisaragiyu", "name": "如月 ゆう",
                        "summary": "① kisaragiyu 转发了 ac______ 的消息：某商品。",
                        "sources": ["x:1", "x:2"]}],
        }
        self.roster = {"kisaragiyu"}
        self.names = {"ac______": "泉彩　SAI　IZUMI"}

    def test_bare_handles_flagged_even_with_own_source(self) -> None:
        errors = gplus_publish.check(self.report, self.sources, self.roster, self.names)
        self.assertTrue(any("bare handle" in e for e in errors), errors)
        self.assertTrue(any("kisaragiyu:" in e for e in errors), errors)

    def test_display_names_pass(self) -> None:
        report = json.loads(json.dumps(self.report, ensure_ascii=False))
        report["highlights"][0]["text"] = "如月 ゆう 转发了 泉彩 的消息，内容是某商品。"
        report["people"][0]["summary"] = "① 如月 ゆう 转发了 泉彩 的消息：某商品。"
        errors = gplus_publish.check(report, self.sources, self.roster, self.names)
        self.assertFalse([e for e in errors if "bare handle" in e or "kisaragiyu:" in e], errors)

    def test_at_handle_ban_still_active(self) -> None:
        report = json.loads(json.dumps(self.report, ensure_ascii=False))
        report["description"] = "见 @kisaragiyu"
        errors = gplus_publish.check(report, self.sources, self.roster, self.names)
        self.assertTrue(any("@handle in narrative" in e for e in errors), errors)


class BaseIndexTests(unittest.TestCase):
    def test_gplus_name_table_uses_roster_not_author_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "config").mkdir(parents=True)
            (root / "src" / "config" / "gplus-roster.json").write_text(
                json.dumps({"accounts": [{"handle": "kisaragiyu", "name": "如月 ゆう"}]},
                           ensure_ascii=False), encoding="utf-8"
            )
            (root / "data").mkdir(parents=True, exist_ok=True)
            (root / "data" / "gplus-author-names.json").write_text(
                json.dumps({"ac______": "泉彩　SAI　IZUMI"}, ensure_ascii=False),
                encoding="utf-8",
            )
            slice_dir = root / "data" / "xreader" / "gplus"
            slice_dir.mkdir(parents=True)
            row = {
                "identity_key": "x:1", "item_id": "1", "publisher": "ac______",
                "published_at": "2026-12-07T10:00:00+09:00", "content": "test",
                "canonical_url": "https://x.com/ac______/status/1",
                "metadata": {"account": "kisaragiyu", "is_retweet": True,
                             "author_name": "大神ミオ🌲ホロライブゲーマーズ🐺"},
            }
            (slice_dir / "2026-12-07.jsonl").write_text(
                json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
            )
            index = base_index.build("261207-gp", root=root)
            meta = index["source"]
            self.assertEqual("如月 ゆう", meta["account_names"]["kisaragiyu"])
            self.assertEqual("泉彩", meta["account_names"]["ac______"])
            self.assertNotIn("大神ミオ", json.dumps(meta, ensure_ascii=False))

    def test_prompt_table_drops_invalid_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v2 = root / "out" / "261207-gp" / "v2"
            v2.mkdir(parents=True)
            (root / "src" / "config").mkdir(parents=True)
            (root / "src" / "config" / "gplus-roster.json").write_text(
                json.dumps({"accounts": [{"handle": "kisaragiyu", "name": "如月 ゆう"}]},
                           ensure_ascii=False), encoding="utf-8"
            )
            (root / "data").mkdir(parents=True, exist_ok=True)
            (root / "data" / "gplus-author-names.json").write_text(
                json.dumps({"ac______": "泉彩　SAI　IZUMI"}, ensure_ascii=False),
                encoding="utf-8",
            )
            (v2 / "base-index.json").write_text(json.dumps({
                "source": {"account_names": {
                    "kisaragiyu": "あまみね🐈3日目西1ふ12b",
                    "ac______": "泉彩　SAI　IZUMI",
                    "bad": "RT @Muvluv_DMS (by @Muvluv_Official)",
                    "self": "self",
                }}
            }, ensure_ascii=False), encoding="utf-8")
            rel, _ = prompts._shared_rules("261207-gp", "detailed", root, "gplus")
            text = (root / rel).read_text(encoding="utf-8")
            self.assertIn("- kisaragiyu: 如月 ゆう", text)
            self.assertIn("- ac______: 泉彩", text)
            self.assertNotIn("あまみね", text)
            self.assertNotIn("RT @", text)
            self.assertNotIn("- self: self", text)


class WeeklyTests(unittest.TestCase):
    def test_weekly_roster_name_is_normalized(self) -> None:
        # 与其它 weekly 测试一致用别名加载，避免 discover 时包路径互相污染。
        import importlib
        import importlib.util

        alias = "_account_names_weekly"
        weekly_dir = ROOT / "weekly"
        if alias not in sys.modules:
            spec = importlib.util.spec_from_file_location(
                alias, weekly_dir / "__init__.py",
                submodule_search_locations=[str(weekly_dir)],
            )
            package = importlib.util.module_from_spec(spec)
            sys.modules[alias] = package
            spec.loader.exec_module(package)
        wconfig = importlib.import_module(alias + ".config")
        Identity = importlib.import_module(alias + ".identity").Identity

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "config").mkdir(parents=True)
            (root / "src" / "config" / "daily-roster-galgame.json").write_text(
                json.dumps({"accounts": [{"handle": "masanlive", "name": "まさん masanlive",
                                          "category": "creator", "role": "main"}]},
                           ensure_ascii=False), encoding="utf-8"
            )
            old = wconfig.ROSTER
            try:
                wconfig.ROSTER = root / "src" / "config" / "daily-roster-galgame.json"
                identity = Identity({"account_class_overrides": {}})
                self.assertEqual("まさん", identity.names["masanlive"])
            finally:
                wconfig.ROSTER = old


if __name__ == "__main__":
    unittest.main()
