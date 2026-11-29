"""周报内容编排回归（2026-11-29）。

覆盖本轮六类改动：事件合并、作品纯度、时效性、图片治理、栏目顺序。
全部用最小合成记录，不依赖 weekly/out 的生成物。
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEEKLY_DIR = ROOT / "weekly"
ALIAS = "_weekly_content_orchestration"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, WEEKLY_DIR / "__init__.py",
        submodule_search_locations=[str(WEEKLY_DIR)],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

content = importlib.import_module(ALIAS + ".content")
config = importlib.import_module(ALIAS + ".config")
draft_export = importlib.import_module(ALIAS + ".draft_export")
image_preview = importlib.import_module(ALIAS + ".image_preview")
render = importlib.import_module(ALIAS + ".render")

RULES = config.load_rules()
WORK = config.WORK
TODAY = date(2026, 11, 29)


def rec(rid: str, text: str, day: str, key: str, *, verdict: str = "admit",
        source_text: str = "", substantive: bool = True) -> dict:
    return {
        "rid": rid, "origin": "clause", "issue": "261128-g", "day": day,
        "text": text, "source_text": source_text,
        "sources": [key], "source_index_all": [key],
        "candidates": [], "groups": [], "handles": [],
        "work_canonical": "ライムライト・レモネードジャム", "column": WORK,
        "verdict": verdict, "substantive": substantive,
    }


class EventMergeTests(unittest.TestCase):
    def setUp(self):
        self.refs = {
            "x:1": {"published_at": "2026-11-27T10:00:00+00:00"},
            "x:2": {"published_at": "2026-11-28T10:00:01+00:00"},
            "x:3": {"published_at": "2026-11-28T10:00:02+00:00"},
        }

    def test_same_order_deadline_merges_and_keeps_all_facts_and_sources(self):
        first = rec("r0001", "ゆずソフト宣传『ライムライト・レモネードジャム』抱枕套接单截至11月30日。",
                    "2026-11-27", "x:1",
                    source_text="抱き枕カバー第四弾の受注受付は11月30日まで")
        second = rec("r0002", "ゆずソフト提醒『ライムライト・レモネードジャム』抱枕套第四弹受理后天23时59分截止，完全受注生产。",
                     "2026-11-28", "x:2",
                     source_text="抱き枕カバー第四弾の受付は明後日23時59分まで。完全受注生産")
        kept, evidence, stats = content.merge_events(
            [first, second], self.refs, RULES, TODAY)
        self.assertEqual(1, len(kept))
        self.assertEqual(["x:1", "x:2"], kept[0]["source_index_all"])
        self.assertIn("11月30日", kept[0]["text"])
        self.assertIn("23时59分", kept[0]["text"])
        self.assertIn("完全受注生产", kept[0]["text"])
        self.assertEqual(1, stats["merged_groups"])
        self.assertEqual("event_merge", evidence[0]["stage"])

    def test_distinct_events_of_same_work_are_not_merged(self):
        release = rec("r0001", "『ライムライト・レモネードジャム』11月27日正式发售。",
                      "2026-11-27", "x:1", source_text="11月27日発売")
        store = rec("r0002", "『ライムライト・レモネードジャム』12月1日开办主题咖啡店。",
                    "2026-11-28", "x:2", source_text="12月1日イベント")
        kept, _, stats = content.merge_events([release, store], self.refs, RULES, TODAY)
        self.assertEqual(2, len(kept))
        self.assertEqual(0, stats["merged_groups"])

    def test_review_record_does_not_drag_admit_group_into_review(self):
        first = rec("r0001", "宣传『ライムライト・レモネードジャム』抱枕套受注截止11月30日。",
                    "2026-11-27", "x:1", source_text="抱き枕カバー第四弾11月30日まで")
        second = rec("r0002", "提醒『ライムライト・レモネードジャム』抱枕套受理到11月30日。",
                     "2026-11-28", "x:2", source_text="抱き枕カバー第四弾11月30日まで")
        hidden = rec("r0003", "同一受注提醒。", "2026-11-28", "x:3",
                     verdict="review", source_text="抱き枕カバー第四弾11月30日まで")
        kept, _, _ = content.merge_events([first, second, hidden], self.refs, RULES, TODAY)
        self.assertEqual(2, len(kept))
        self.assertEqual("review", kept[1]["verdict"])
        self.assertEqual("admit", kept[0]["verdict"])

    def test_work_only_signature_never_merges_unrelated_news(self):
        a = rec("r0001", "『ライムライト・レモネードジャム』公布新CG。",
                "2026-11-27", "x:1", source_text="新CG公開")
        b = rec("r0002", "『ライムライト・レモネードジャム』声优节目更新。",
                "2026-11-28", "x:2", source_text="ラジオ更新")
        kept, _, stats = content.merge_events([a, b], self.refs, RULES, TODAY)
        self.assertEqual(2, len(kept))
        self.assertEqual(0, stats["merged_groups"])

    def test_steam_launch_announcements_merge_into_one_clause_row(self):
        rows = []
        for rid, key, text, source in [
            ("r0001", "x:1", "宣布『虹彩都市』即将登陆Steam，支持日语、英语与简体中文。",
             "《虹彩都市》将在近期登陆Steam平台，支持日英简中三种语言"),
            ("r0002", "x:2", "公布『虹彩都市』Steam版发售决定，商店页已公开、发售日近期公布。",
             "『虹彩都市』Steam版の発売が決定！本日よりSteamストアページを公開しました"),
            ("r0003", "x:3", "公布『虹彩都市』官中页面上线，Steam商店页公开。",
             "2025年11月28日发售的《虹彩都市》今天带官中的Steam页面已上线"),
        ]:
            row = rec(rid, text, "2026-11-28", key, source_text=source)
            row["work_canonical"] = "虹彩都市"
            rows.append(row)
        highlight = rec("r0004", "Key宣布『虹彩都市』Steam版发售决定，支持多语言。",
                        "2026-11-28", "x:1", source_text="Steam版発売決定")
        highlight["origin"] = "highlight"
        highlight["work_canonical"] = "虹彩都市"
        rows.append(highlight)

        kept, evidence, stats = content.merge_events(rows, self.refs, RULES, TODAY)
        self.assertEqual(1, len(kept))
        self.assertEqual("clause", kept[0]["origin"])
        self.assertEqual(["x:1", "x:2", "x:3"], kept[0]["source_index_all"])
        self.assertIn("支持日语、英语与简体中文", kept[0]["text"])
        self.assertIn("官中页面上线", kept[0]["text"])
        self.assertEqual(3, stats["merged_records"])
        self.assertEqual(1, stats["merged_groups"])

    def test_platform_launch_with_explicit_date_stays_separate(self):
        a = rec("r0001", "宣布『虹彩都市』即将登陆Steam，支持日语、英语与简体中文。",
                "2026-11-28", "x:1", source_text="Steam版の発売が決定")
        a["work_canonical"] = "虹彩都市"
        b = rec("r0002", "『虹彩都市』12月18日Steam版正式发售。",
                "2026-11-28", "x:2", source_text="12月18日発売")
        b["work_canonical"] = "虹彩都市"
        kept, _, stats = content.merge_events([a, b], self.refs, RULES, TODAY)
        self.assertEqual(2, len(kept))
        self.assertEqual(0, stats["merged_groups"])


class PurityTests(unittest.TestCase):
    def test_birthday_prefix_is_removed_without_touching_work_fact(self):
        text = "给黑泽真希过生日，同时放出『虚妄爱丽丝 -岐梦重缘-』11月27日Steam发售"
        stripped, removed = content.strip_mixed_birthday(text, RULES.get("purity") or {})
        self.assertIn("黑泽真希", removed)
        self.assertNotIn("过生日", stripped)
        self.assertIn("『虚妄爱丽丝 -岐梦重缘-』11月27日Steam发售", stripped)

    def test_cross_work_title_is_flagged_not_guessed(self):
        record = rec("r0001", "报道『虚妄爱丽丝 -岐梦重缘-』开售与『铁堡的灰烬之花』完工。",
                     "2026-11-28", "x:1")
        record["work_canonical"] = "虚妄爱丽丝-岐梦重缘-"
        info = content.purity_check(record, {"虚妄爱丽丝 -岐梦重缘-", "铁堡的灰烬之花"},
                                    RULES.get("purity") or {})
        self.assertTrue(info["needs_review"])
        self.assertIn("铁堡的灰烬之花", info["cross_work_titles"])


class TemporalTests(unittest.TestCase):
    def test_past_notice_uses_past_tense_and_never_claims_it_happened(self):
        text = "预告11月28日20时的直播，并公开 staff 评论栏目「かぎコメ」新一篇"
        info = content.temporal_check(text, {"x:1": {"published_at": "2026-11-27T10:00:00+00:00"}},
                                      ["x:1"], TODAY, RULES.get("temporal") or {})
        self.assertEqual("stale_notice", info["temporal_class"])
        self.assertEqual("rewrite_keep", info["editorial_action"])
        self.assertTrue(info["rewrite"].startswith("曾预告"))
        self.assertNotIn("已举行", info["rewrite"])

    def test_anniversary_is_kept_as_history(self):
        info = content.temporal_check(
            "回顾当日旧作周年：『智代アフター ～It’s a Wonderful Life～』满21年",
            {}, [], TODAY, RULES.get("temporal") or {})
        self.assertEqual("history", info["temporal_class"])
        self.assertEqual("keep", info["editorial_action"])


class ImageGovernanceTests(unittest.TestCase):
    def test_game_key_merges_fullwidth_and_punctuation_variants(self):
        self.assertEqual(
            image_preview.game_key("『きまぐれテンプテーション３』"),
            image_preview.game_key("『きまぐれテンプテーション3』"))

    def test_role_prefers_key_visual_and_promotion_is_lowest(self):
        cfg = RULES.get("image_governance") or {}
        self.assertEqual("key_visual", image_preview.image_role("公开主视觉图", cfg))
        self.assertEqual("promo", image_preview.image_role("折扣优惠倒计时", cfg))

    def test_at_most_three_images_per_game(self):
        game = "『テストゲーム』"
        key = image_preview.game_key(game)
        rows = [
            {"item_key": f"i{i}", "game_key": key, "image_role": "promo",
             "sentence": f"第{i}条消息", "images": [f"u{i}"],
             "photo_links": [f"https://x.com/a/status/{i}/photo/1"]}
            for i in range(5)
        ]
        text = "\n".join(["#### " + game] + [f"- 第{i}条消息" for i in range(5)]) + "\n"
        with_images, n = draft_export._insert_images(text, {key: rows}, prefer_local=False)
        self.assertEqual(3, n)
        self.assertEqual(3, with_images.count("[![首图]"))

    def test_group_keys_with_images_maps_eligible_rows(self):
        data = {"sections": [{
            "key": "s1", "label": "Brand", "column": WORK,
            "items": [{"key": "i1", "group_key": "g1", "group_label": "『甲』"}],
        }]}
        payload = {"eligible": [{"item_key": "i1", "game_key": "甲", "qualified": True}],
                   "reused": []}
        self.assertEqual({"g1"}, image_preview.group_keys_with_images(payload, data))

    def test_groups_with_images_sort_before_plain_groups_in_brand(self):
        def item(key: str, group: str, label: str) -> dict:
            return {"key": key, "sentence": f"{label}消息", "display_column": WORK,
                    "group_key": group, "group_label": f"『{label}』",
                    "sources": [], "is_official": False}
        data = {
            "format": {}, "bilibili_lines": [],
            "sections": [{"key": "s1", "label": "Brand", "column": WORK,
                          "brand_url": "",
                          "items": [item("i1", "g1", "无图"),
                                    item("i2", "g2", "有图")]}],
        }
        decisions = {"section_order": ["s1"], "item_order": {"s1": ["i1", "i2"]},
                     "deleted_sections": [], "deleted_items": []}
        result = render.collect(data, decisions, image_groups={"g2"})
        self.assertEqual(["『有图』", "『无图』"],
                         [g["label"] for g in result["brands"][WORK]["Brand"].values()])


if __name__ == "__main__":
    unittest.main()
