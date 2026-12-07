"""review / drop 候选池可恢复回归（2026-11-29）。

旧实现只有 admit 进筛选数据，119 条 review 与 25 条 drop 静默出局，界面上
既看不到也无法恢复。这里钉住：三种裁决都进过滤数据，人工裁决优先且留证据。
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIAS = "_weekly_root_review_pool"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, ROOT / "weekly" / "__init__.py",
        submodule_search_locations=[str(ROOT / "weekly")],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

pipeline = importlib.import_module(ALIAS + ".pipeline")
render = importlib.import_module(ALIAS + ".render")
config = importlib.import_module(ALIAS + ".config")
RULES = config.load_rules()


def _corpus(with_source: bool = True) -> dict:
    key = "x:1"
    refs = {
        key: {
            "url": "https://x.com/Moepedia_net/status/1",
            "text": "新作『テストゲーム』の発売が決定しました。",
            "origin_text": "新作『テストゲーム』の発売が決定しました。",
            "origin_titles": ["テストゲーム"],
            "origin_quoted_text": "",
            "author": "Moepedia", "author_username": "Moepedia_net",
            "published_at": "2026-11-23T00:00:00+00:00",
        }
    }
    return {
        "schema_version": 1,
        "window": {"start": "2026-11-23", "end": "2026-11-23"},
        "issues": ["261123-g"], "indexed_issues": ["261123-g"], "prose_only_issues": [],
        "source_refs": refs,
        "candidates": [{
            "clause_id": "261123-g/Moepedia_net#1", "issue": "261123-g",
            "day": "2026-11-23", "handle": "Moepedia_net",
            "group": "『テストゲーム』", "group_fallback": False,
            # 挂 keep_if 信号（业界 / 销量 / 排行），让 Moepedia_net（other 类）
            # 的规则裁决真的是 admit，才能测「人工 drop 覆盖规则 admit」。
            "text": "新作发售决定，业界销量排行公布。",
            "context": "新作发售决定，业界销量排行公布。",
            "sources": [key] if with_source else [],
            "precision": "row", "dedupe_key": key if with_source else "solo:1",
        }],
        "daily_rows": [], "titles": ["テストゲーム"],
        "original_titles": ["テストゲーム"], "chinese_titles": [], "stats": {},
    }


class ReviewPoolTests(unittest.TestCase):
    def test_review_and_drop_are_visible_in_filter_data(self):
        result = pipeline.run(_corpus(with_source=False), RULES)
        self.assertEqual("review", result["records"][0]["verdict"])
        pool = render.build_review_pool(result)
        self.assertEqual(1, len(pool))
        self.assertEqual("review", pool[0]["verdict"])
        self.assertTrue(pool[0]["verdict_reason"])
        self.assertEqual("review", render.default_decisions(
            render.build_editor_data(result, "Galgame 周报", "lead"))["record_verdicts"]["r0001"]["action"])

    def test_human_restore_overrides_rule_and_is_recorded(self):
        result = pipeline.run(_corpus(with_source=False), RULES)
        self.assertEqual("review", result["records"][0]["verdict"])
        decisions = {"record_verdicts": {
            "r0001": {"action": "restore", "column": "作品情报", "by": "audit-test",
                      "reason": "有原推出处，误入 review"}}}
        restored = pipeline.run(_corpus(with_source=False), RULES, decisions=decisions)
        rec = restored["records"][0]
        self.assertEqual("admit", rec["verdict"])
        self.assertTrue(rec["human_override"])
        self.assertEqual(1, restored["stats"]["human_overrides"])
        self.assertEqual(1, restored["stats"]["verdicts_before_override"]["review"])
        self.assertEqual(1, len(restored["sections"]), "恢复后条目应进入出稿结构")
        self.assertEqual("audit-test", restored["evidence"]["human_overrides"][0]["by"])

    def test_human_drop_overrides_rule(self):
        result = pipeline.run(_corpus(), RULES)
        self.assertEqual("admit", result["records"][0]["verdict"])
        decisions = {"record_verdicts": {
            "r0001": {"action": "drop", "by": "audit-test", "reason": "重复"}}}
        dropped = pipeline.run(_corpus(), RULES, decisions=decisions)
        self.assertEqual("drop", dropped["records"][0]["verdict"])
        self.assertEqual([], dropped["sections"])

    def test_rule_snapshot_does_not_lock_new_work(self):
        """vol.003.1 分栏回归：source=rule 的默认快照不是人工裁决，不能关掉新作上提。"""
        snapshot = {"record_verdicts": {
            "r0001": {"action": "admit", "column": config.WORK, "source": "rule"}}}
        result = pipeline.run(_corpus(), RULES, decisions=snapshot)
        item = result["sections"][0]["items"][0]
        self.assertEqual(0, result["stats"]["human_overrides"])
        self.assertFalse(item["human_locked"])
        self.assertEqual(config.NEW, item["display_column"])

        # 旧版编辑器直接在规则快照上改裁决：source 仍是 rule，但带 by，仍按人工处理。
        legacy_human = {"record_verdicts": {
            "r0001": {"action": "admit", "column": config.WORK,
                      "source": "rule", "by": "weekly-editor"}}}
        locked = pipeline.run(_corpus(), RULES, decisions=legacy_human)
        item2 = locked["sections"][0]["items"][0]
        self.assertTrue(item2["human_locked"])
        self.assertEqual(config.WORK, item2["display_column"])

    def test_render_all_keeps_existing_human_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            base = pipeline.run(_corpus(with_source=False), RULES)
            first = render.render_all(base, out)
            # render_all 读回的是完整 decisions.json（带 window / record_verdicts），
            # 不是光秃秃的 record_verdicts 映射。照编辑器真实行为改那一份。
            import json
            decisions = json.loads((out / "decisions.json").read_text(encoding="utf-8"))
            decisions["record_verdicts"]["r0001"] = {
                "action": "restore", "column": "作品情报", "by": "tester"}
            (out / "decisions.json").write_text(
                json.dumps(decisions, ensure_ascii=False), encoding="utf-8")
            prior = json.loads((out / "decisions.json").read_text(encoding="utf-8"))
            result = pipeline.run(_corpus(with_source=False), RULES, decisions=prior)
            second = render.render_all(result, out, decisions=prior)
            self.assertEqual("restore", second["record_verdicts"]["r0001"]["action"])
            evidence = json.loads((out / "evidence" / "human-overrides.json").read_text(encoding="utf-8"))
            self.assertEqual("tester", evidence[0]["by"])

    def test_render_all_adds_new_default_deletions(self):
        """新条目被规则默认排除时，旧 decisions 不能把它挡在删除列表外。"""
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = pipeline.run(_corpus(), RULES)
            data = render.build_editor_data(result, "Galgame 周报", "lead")
            old = render.default_decisions(data)
            old["item_order"]["synthetic"] = ["old:key", "new:key"]
            old["deleted_items"] = ["old:key"]
            with mock.patch.object(render, "default_decisions", return_value=old):
                render.render_all(result, out)
            prior = json.loads((out / "decisions.json").read_text(encoding="utf-8"))

            fresh = dict(old)
            fresh["deleted_items"] = ["old:key", "new:key"]
            with mock.patch.object(render, "default_decisions", return_value=fresh):
                render.render_all(result, out, decisions=prior)
            merged = json.loads((out / "decisions.json").read_text(encoding="utf-8"))
            self.assertIn("new:key", merged["deleted_items"])
            self.assertNotIn("new:key", prior["deleted_items"])


if __name__ == "__main__":
    unittest.main()
