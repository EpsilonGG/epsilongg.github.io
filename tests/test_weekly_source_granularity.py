"""来源粒度的生日 / 实质 / 过期判定回归（2026-11-29 Key 误删事故）。

事故：一条把「尾道文弥生日」和「红烧天堂英文服 EX 周期延长」合并成的日报行，
因为中文句子里没出现词表里的「发售/更新」，被生日规则默认排除，实质新闻
跟着一起消失。修法是判定下沉到来源粒度：任一来源有实质事实就豁免；过期也
只在**全部来源都过期**时才整条删。
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIAS = "_weekly_root_source_granularity"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, ROOT / "weekly" / "__init__.py",
        submodule_search_locations=[str(ROOT / "weekly")],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

pipeline = importlib.import_module(ALIAS + ".pipeline")
config = importlib.import_module(ALIAS + ".config")
RULES = config.load_rules()
TODAY = date(2026, 11, 23)


def _ref(text: str, published: str = "2026-11-23T00:00:00+00:00") -> dict:
    return {"text": text, "origin_text": text, "published_at": published}


def _record(text: str, sources: list[str]) -> dict:
    return {"rid": "r0001", "day": "2026-11-23", "text": text,
            "sources": sources, "source_index_all": sources,
            "source_text": "", "source_titles": [], "origin": "clause"}


class SourceGranularityTests(unittest.TestCase):
    def test_birthday_plus_substantive_source_is_exempt(self):
        refs = {
            "x:1": _ref("今天「11月23日」祝尾道文弥生日快乐！"),
            "x:2": _ref("英文服异时层EX周期延长，11月24日更新。"),
        }
        # 中文合并句刻意不带任何 substantive 词——旧逻辑正是据此误删。
        rec = _record("给anemoi的尾道文弥过生日，另报红烧天堂英文服也有消息。",
                      ["x:1", "x:2"])
        flags = pipeline.source_flags(refs, ["x:1", "x:2"], RULES, TODAY)
        self.assertTrue(flags[0]["birthday"])
        self.assertFalse(flags[0]["substantive"])
        self.assertTrue(flags[1]["substantive"])
        pipeline.annotate([rec], RULES, today=TODAY, refs=refs)
        self.assertTrue(rec["birthday"])
        self.assertTrue(rec["substantive"])
        self.assertTrue(rec["birthday_exempt"], "任一来源有实质事实，生日默认删除必须豁免")

    def test_birthday_only_stays_hidden(self):
        refs = {"x:1": _ref("今天祝尾道文弥生日快乐！")}
        rec = _record("给尾道文弥过生日。", ["x:1"])
        pipeline.annotate([rec], RULES, today=TODAY, refs=refs)
        self.assertTrue(rec["birthday"])
        self.assertFalse(rec["birthday_exempt"])

    def test_partial_expiry_keeps_other_sources(self):
        refs = {
            "x:1": _ref("后日通贩 11月20日截止，限定挂画。", "2026-11-19T00:00:00+00:00"),
            "x:2": _ref("新作発売决定。", "2026-11-23T00:00:00+00:00"),
        }
        rec = _record("限定挂画通贩与另一条新作消息。", ["x:1", "x:2"])
        pipeline.annotate([rec], RULES, today=TODAY, refs=refs)
        self.assertEqual(["x:1"], rec["expired_sources"])
        self.assertFalse(rec["expiry"]["drop"], "部分来源过期不能整条删")

    def test_all_sources_expired_still_drops(self):
        refs = {
            "x:1": _ref("后日通贩 11月20日截止，限定挂画。", "2026-11-19T00:00:00+00:00"),
            "x:2": _ref("另一通贩 11月21日截止。", "2026-11-19T00:00:00+00:00"),
        }
        rec = _record("两条通贩都结束了。", ["x:1", "x:2"])
        pipeline.annotate([rec], RULES, today=TODAY, refs=refs)
        self.assertEqual({"x:1", "x:2"}, set(rec["expired_sources"]))
        self.assertTrue(rec["expiry"]["drop"])

    def test_formed_date_is_jst(self):
        self.assertEqual(9, config.JST.utcoffset(None).total_seconds() // 3600)
        self.assertIsInstance(config.jst_today(), date)


if __name__ == "__main__":
    unittest.main()
