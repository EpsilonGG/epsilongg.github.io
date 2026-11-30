"""周报第四展示栏「B站动态」的回归（2026-11-12 用户裁决）。

守住四条不能悄悄坏掉的口径：

* 第四栏是**展示层**新增的一个值，归栏三值不动，前三栏顺序不动；
* B 站正本走只读旁路：`source_refs` / `candidates` / `daily_rows` 一个键都不加，
  所以作品情报、业界动向与历史回测逐字不变；
* B 站行先在展示层过 2026-11-21 裁决的三道闸门：过期贩卖删掉；认得出
  品牌/游戏的并进原品牌-游戏子集（栏目随原组）；认不出的以 B 站账号名义
  统一落到作品动向（作品情报），一律不进新作；
* 每条正文只留一条 `[发布者](B站原文)` 链接，裸 URL 全部剥掉；
* 同个账号的归到一起（归并单位「账号 × 作品小标题」），合并后超过 150 字就概括，
  而条件信号仍按**逐条**判定，不因归并改变「新作」结论。
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WEEKLY_DIR = ROOT / "weekly"
# 与 test_weekly_game_routing.py 同样按文件路径挂别名：`unittest discover -s tests`
# 会把 scripts/ 插到 sys.path 前面，直接 `import weekly` 会拿到 scripts/weekly/ 旧包。
ALIAS = "_weekly_root_pipeline"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, WEEKLY_DIR / "__init__.py",
        submodule_search_locations=[str(WEEKLY_DIR)],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

bili = importlib.import_module(ALIAS + ".bilibili")
config = importlib.import_module(ALIAS + ".config")
render = importlib.import_module(ALIAS + ".render")
editor = importlib.import_module(ALIAS + ".editor")
highlight = importlib.import_module(ALIAS + ".highlight")
gr = importlib.import_module(ALIAS + ".game_routing")
RULES = config.load_rules()

PUBLISHER = "HOOKSOFT公式"
URL = "https://www.bilibili.com/opus/1265219746759966722"


def _record(key: str, content: str, url: str = URL,
            publisher: str = PUBLISHER) -> str:
    return json.dumps({
        "identity_key": key,
        "source_id": "bilibili",
        "item_id": key.split(":", 1)[-1],
        "content": content,
        "publisher": publisher,
        "canonical_url": url,
        "published_at": "2026-11-10T05:45:15+00:00",
        "metadata": {"account": "bili_3632310624717268",
                     "uid": "3632310624717268", "tag": "B站Gal"},
    }, ensure_ascii=False)


def _corpus(rows: list[dict]) -> dict:
    """build_lines() 能吃的最小语料形状（attach() 的输出）。"""
    return {"issues": ["261110-g"], "bilibili": rows, "titles": [],
            "source_refs": {}, "candidates": [], "daily_rows": []}


def _row(key: str, content: str, url: str = URL) -> dict:
    return {"key": key, "day": "2026-11-10", "url": url, "content": content,
            "publisher": PUBLISHER, "handle": "bili_3632310624717268",
            "published_at": "2026-11-10T05:45:15+00:00",
            "source_file": "data/bilibili/galgame/2026-11-10.jsonl"}


class ColumnConfigTests(unittest.TestCase):
    def test_four_display_columns_with_bilibili_last(self):
        self.assertEqual(tuple(config.DISPLAY_COLUMNS),
                         ("新作", "作品情报", "业界动向", "B站动态"))
        self.assertEqual(config.BILI_VIEW, "B站动态")
        self.assertEqual((config.NEW, config.WORK_VIEW, config.INDUSTRY_VIEW),
                         ("新作", "作品情报", "业界动向"))

    def test_evidence_columns_are_untouched(self):
        self.assertEqual(tuple(config.COLUMNS),
                         ("作品情报", "品牌动向", "业界动向"))

    def test_rules_carry_the_second_source_config(self):
        cfg = RULES["bilibili"]
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["source_dir"], "data/bilibili/galgame")
        self.assertEqual(cfg["no_game_label"], "动态")
        self.assertNotEqual(cfg["no_game_label"], gr.NO_GAME)
        self.assertIn("HIKARIFIELD", cfg["never_new_publishers"])
        self.assertIn("Galgame批评", cfg["never_new_publishers"])
        self.assertTrue(bili.is_never_new_publisher("HIKARI-FIELD", RULES))
        self.assertTrue(bili.is_never_new_publisher("HIKARIFIELD", RULES))
        self.assertTrue(bili.is_never_new_publisher("Galgame批评", RULES))
        # 繁体写法也命中：名单里的显示名随时可能被改成「批評」。
        self.assertTrue(bili.is_never_new_publisher("Galgame批評", RULES))
        self.assertFalse(bili.is_never_new_publisher("HOOKSOFT", RULES))
        self.assertFalse(bili.is_never_new_publisher("Galgame公式", RULES))
        self.assertEqual(config.BILIBILI, ROOT / "data" / "bilibili" / "galgame")


class CleanTextTests(unittest.TestCase):
    def test_bare_urls_newlines_and_spaces_are_removed(self):
        text = "第一行 https://t.co/abc?x=1\n第二行  https://www.bilibili.com/opus/1  继续"
        out = bili.clean_text(text, set(), RULES["brackets"])
        self.assertNotIn("http://", out)
        self.assertNotIn("https://", out)
        self.assertNotIn("\n", out)
        self.assertIn("第一行", out)
        self.assertIn("继续", out)
        self.assertNotIn("  ", out)

    def test_bracket_normalization_is_idempotent(self):
        text = "《一夜之后》与『Sugar*Style』的「角色」介绍"
        once = bili.clean_text(text, {"一夜之后"}, RULES["brackets"])
        twice = bili.clean_text(once, {"一夜之后"}, RULES["brackets"])
        self.assertEqual(once, twice)
        self.assertIn("『一夜之后』", once)

    def test_read_json_line_only_accepts_objects(self):
        self.assertEqual(bili.read_json_line("[1, 2]"), {})
        self.assertEqual(bili.read_json_line("42"), {})
        with self.assertRaises(json.JSONDecodeError):
            bili.read_json_line("{not json")


class AttachIsolationTests(unittest.TestCase):
    def _attached(self, lines: list[str]):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "2026-11-10.jsonl").write_text(
                "\n".join(lines) + "\n", encoding="utf-8")
            # 261110-g 的覆盖日就是 2026-11-10，缺文件的日子直接跳过。
            with mock.patch.object(bili, "BILIBILI", folder):
                return bili.attach({
                    "issues": ["261110-g", "261109-g"],
                    "source_refs": {"x:1": {"url": "https://x.com/a/status/1"}},
                    "candidates": [{"key": "x:1"}],
                    "daily_rows": [{"key": "x:1"}],
                    "stats": {"items": 1},
                }, RULES)

    def test_source_index_and_x_side_rows_are_byte_identical(self):
        payload = self._attached([_record("bilibili:1", "『X』发售日期公布")])
        self.assertIsNotNone(payload)
        self.assertEqual(set(payload["source_refs"]), {"x:1"})
        self.assertEqual(payload["candidates"], [{"key": "x:1"}])
        self.assertEqual(payload["daily_rows"], [{"key": "x:1"}])
        self.assertEqual(payload["stats"]["items"], 1)
        self.assertEqual(payload["stats"]["bilibili_rows"], 1)
        self.assertEqual(payload["bilibili"][0]["source_file"],
                         "data/bilibili/galgame/2026-11-10.jsonl")
        self.assertEqual(payload["bilibili_refs"]["bilibili:1"]["origin"], "bilibili")

    def test_bad_lines_duplicates_and_foreign_keys_are_dropped(self):
        payload = self._attached([
            "", "{oops", "[1, 2]", "{}",
            _record("bilibili:1", "第一条"),
            _record("bilibili:1", "重复的同一条"),
            _record("x:1", "这不是 B 站动态"),
            _record("bilibili:2", "第二条", url=""),
        ])
        self.assertEqual([r["key"] for r in payload["bilibili"]], ["bilibili:1"])
        self.assertEqual(payload["bilibili"][0]["content"], "第一条")
        self.assertEqual(set(payload["bilibili_refs"]), {"bilibili:1"})

    def test_expired_sale_is_dropped_but_active_sale_stays(self):
        # attach() 的「今天」来自 config.jst_today()，不是 date.today()。
        # 2026-12-01 发现：原先只替换 bili.date，真实日期越过 11-30 后
        # 两条促销都被判过期，测试变成随日历失效的假阴性；改成替换实际入口。
        with mock.patch.object(bili, "jst_today", lambda: date(2026, 11, 21)):
            payload = self._attached([
                _record("bilibili:1", "促销 11月1日まで，限定特卖"),
                _record("bilibili:2", "促销 11月30日まで，限定特卖"),
            ])
        self.assertEqual([r["key"] for r in payload["bilibili"]], ["bilibili:2"])
        self.assertEqual(payload["stats"]["bilibili_expired_sales"], 1)

    def test_expired_sale_without_end_date_is_kept(self):
        payload = self._attached([_record("bilibili:1", "セール開催中、详细稍后公开")])
        self.assertEqual(len(payload["bilibili"]), 1)

    def test_disabled_config_returns_no_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "2026-11-10.jsonl").write_text(
                _record("bilibili:1", "一条") + "\n", encoding="utf-8")
            with mock.patch.object(bili, "BILIBILI", folder):
                payload = bili.attach(
                    {"issues": ["261110-g"], "stats": {}},
                    dict(RULES, bilibili={**RULES["bilibili"], "enabled": False}))
        self.assertEqual(payload["bilibili"], [])
        self.assertEqual(payload["bilibili_refs"], {})
        self.assertEqual(payload["stats"]["bilibili_rows"], 0)

    def test_source_files_dedupes_the_same_covered_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "2026-11-10.jsonl").write_text("", encoding="utf-8")
            with mock.patch.object(bili, "BILIBILI", folder):
                files = bili.source_files(["261110-g", "261110-g2", "261109-g"])
        self.assertEqual([day for day, _ in files], ["2026-11-10"])


class GateRoutingTests(unittest.TestCase):
    """2026-11-21 三道闸门：过期贩卖删、认亲并子集、未认亲落作品动向。"""

    def _lines(self, *texts: str, data: dict | None = None) -> list[dict]:
        return bili.build_lines(_corpus([
            _row(f"bilibili:{i}", text) for i, text in enumerate(texts)
        ]), RULES, data)

    @staticmethod
    def _x_data() -> dict:
        return {"sections": [{
            "label": "ゆずソフト",
            "items": [
                {"key": "x:1", "group_key": "g:game", "group_label": "『GameA』",
                 "work_canonical": "GameA", "display_column": config.NEW,
                 "sentence": "『GameA』新作公开"},
                {"key": "x:2", "group_key": "g:brand", "group_label": "品牌动向",
                 "work_canonical": "", "display_column": config.WORK,
                 "sentence": "品牌动向"},
            ],
        }]}

    def test_unmatched_rows_never_enter_new_work_even_with_release_signal(self):
        lines = self._lines(
            "『X』发售日期公布，12 月 25 日发售",
            "『X』公布了一段角色介绍",
            "『Y』Switch 版促销最后一天",
        )
        by_key = {x["key"]: x for x in lines}
        self.assertEqual(len(lines), 2)
        self.assertEqual(by_key["bilibili:0"]["count"], 2)
        self.assertEqual(by_key["bilibili:0"]["keys"], ["bilibili:0", "bilibili:1"])
        for row in lines:
            self.assertEqual(row["column"], config.WORK)
            self.assertFalse(row["mapped"])
            self.assertFalse(row["new_work"])
            self.assertTrue(row["brand"].startswith("B站 · "))
        self.assertEqual(by_key["bilibili:0"]["glabel"], "『X』")

    def test_conditional_signal_still_keeps_sentence_granularity(self):
        lines = self._lines("『W』公开新CG", "『W』角色介绍公开")
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["column"], config.WORK)
        self.assertEqual(lines[0]["sentences"],
                         ["『W』公开新CG", "『W』角色介绍公开"])

    def test_no_game_rows_keep_a_safe_label_in_work_column(self):
        lines = self._lines("【通知】秋叶原活动照常举行 " + URL)
        row = lines[0]
        self.assertEqual(row["column"], config.WORK)
        self.assertEqual(row["glabel"], RULES["bilibili"]["no_game_label"])
        self.assertNotEqual(row["glabel"], gr.NO_GAME)
        self.assertEqual(row["group_label"], gr.NO_GAME)
        self.assertFalse(row["mapped"])

    def test_matched_game_joins_the_original_brand_game_subset(self):
        lines = self._lines("『GameA』海外版发售决定", data=self._x_data())
        self.assertEqual(len(lines), 1)
        row = lines[0]
        self.assertTrue(row["mapped"])
        self.assertTrue(row["mapped_game"])
        self.assertEqual(row["column"], config.NEW)
        self.assertEqual(row["brand"], "ゆずソフト")
        self.assertEqual(row["gkey"], "g:game")
        self.assertEqual(row["glabel"], "『GameA』")

    def test_matched_brand_only_joins_brand_movement_in_work_column(self):
        corpus = _corpus([dict(_row("bilibili:0", "新周边通贩开始"),
                               publisher="ゆずソフト公式")])
        lines = bili.build_lines(corpus, RULES, self._x_data())
        row = lines[0]
        self.assertTrue(row["mapped"])
        self.assertFalse(row["mapped_game"])
        self.assertEqual(row["column"], config.WORK)
        self.assertEqual(row["brand"], "ゆずソフト")
        self.assertEqual(row["gkey"], "g:brand")
        self.assertEqual(row["glabel"], "品牌动向")

    def test_hikari_field_stays_in_work_even_when_matched_game_is_new(self):
        corpus = _corpus([dict(
            _row("bilibili:0", "『GameA』官方中文版促销中"),
            publisher="HIKARI-FIELD")])
        lines = bili.build_lines(corpus, RULES, self._x_data())
        row = lines[0]
        # 认亲照旧并进原游戏子集，但 HIKARIFIELD 的栏目被强制留在作品情报。
        self.assertTrue(row["mapped"])
        self.assertTrue(row["mapped_game"])
        self.assertTrue(row["never_new"])
        self.assertEqual(row["column"], config.WORK)
        self.assertFalse(row["new_work"])
        self.assertEqual(row["gkey"], "g:game")
        self.assertEqual(row["brand"], "ゆずソフト")

    def test_hikari_mention_by_other_account_is_not_blocked(self):
        """2026-11-22 用户裁决：只拦 HIKARIFIELD 自己发的号，别家转述不拦。

        汉化 / 多语 / 海外版决定本身是新作证据，柚子社official 发这类消息照进新作。
        """
        corpus = _corpus([dict(
            _row("bilibili:0", "『GameA』确定推出海外版，由 HIKARIFIELD 发行"),
            publisher="柚子社official")])
        row = bili.build_lines(corpus, RULES, self._x_data())[0]
        self.assertFalse(row["never_new"])
        self.assertEqual(row["column"], config.NEW)
        # 成稿闸门也不能被正文里的 HIKARIFIELD 触发：只看两个结构位。
        markdown = ("## 新作\n\n### ゆずソフト\n\n- [柚子社official](https://www.bilibili.com/opus/1)："
                    "『GameA』确定推出海外版，由 HIKARIFIELD 发行 [原文](https://x.com/a/status/1)\n")
        self.assertEqual(bili.new_section_hits(markdown, RULES), [])

    def test_galgame_critique_weekly_column_stays_in_work_even_when_it_names_a_new_game(self):
        # 【Gal周报】一条专栏里会同时提到十几部新作，按作品名认亲必被误提进新作；
        # 发布者在 never_new_publishers 里，所以即使认亲成功也强制留在作品情报。
        corpus = _corpus([dict(
            _row("bilibili:0", "【Gal周报269期】『GameA』新作发表，『GameB』体验版公开"),
            publisher="Galgame批评")])
        row = bili.build_lines(corpus, RULES, self._x_data())[0]
        self.assertTrue(row["mapped"])
        self.assertTrue(row["mapped_game"])
        self.assertTrue(row["never_new"])
        self.assertEqual(row["column"], config.WORK)
        self.assertFalse(row["new_work"])

    def test_alias_table_folds_latin_title_onto_japanese_game(self):
        # 2026-11-21：B 站正文写拉丁名（LimeLight Lemonade Jam），X 侧写日文名
        # （ライムライト・レモネードジャム），不查别名表就会另起一个
        # `B站 · 柚子社official` 的重复小标题，还把同一条消息留在作品情报。
        data = {"sections": [{
            "label": "ゆずソフト",
            "items": [{"key": "x:1", "group_key": "g:yuzu",
                       "group_label": "『ライムライト・レモネードジャム』",
                       "work_canonical": "ライムライト・レモネードジャム",
                       "display_column": config.NEW,
                       "sentence": "『ライムライト・レモネードジャム』海外版发售决定"}],
        }]}
        corpus = _corpus([_row(
            "bilibili:0", "柚子社最新作『LimeLight Lemonade Jam』确定推出海外版")])
        row = bili.build_lines(corpus, RULES, data)[0]
        self.assertTrue(row["mapped"])
        self.assertTrue(row["mapped_game"])
        self.assertEqual(row["brand"], "ゆずソフト")
        self.assertEqual(row["gkey"], "g:yuzu")
        self.assertEqual(row["glabel"], "『ライムライト・レモネードジャム』")
        self.assertEqual(row["column"], config.NEW)

    def test_every_row_has_one_publisher_link_and_no_bare_url(self):
        lines = self._lines("『X』发售日期公布 " + URL + " 详情",
                            "普通通知 https://t.co/abc 结束")
        for row in lines:
            with self.subTest(key=row["key"]):
                self.assertEqual(row["column"], config.WORK)
                self.assertTrue(row["text"].startswith("- [" + PUBLISHER + "](" + URL + ")："))
                self.assertEqual(row["text"].count("http"), 1)
                self.assertTrue(row["brand"].startswith("B站 · "))
                self.assertFalse(row["official"])

    def test_disabled_or_three_column_layout_returns_no_rows(self):
        corpus = _corpus([_row("bilibili:0", "『X』发售日期公布")])
        self.assertEqual(bili.build_lines(corpus, dict(
            RULES, bilibili={**RULES["bilibili"], "enabled": False})), [])
        with mock.patch.object(bili, "BILI_VIEW", ""):
            self.assertEqual(bili.build_lines(corpus, RULES), [])


class NewSectionGuardTests(unittest.TestCase):
    """成稿层闸门：never-new 发布者一条都不许排进「新作」。

    行级校验只看 `row["column"]`；行被认亲并进游戏组之后，落哪一栏由组决定。
    所以 `weekly check` 还要扫渲染结果——这一组就是那个扫描的回归。
    """

    def test_structural_hits_inside_new_are_reported(self):
        md = ("## 新作\n\n### B站 · Galgame批评\n"
              "- [Galgame批评](https://www.bilibili.com/opus/1)：一条周报\n"
              "\n## 作品情报\n")
        self.assertEqual(bili.new_section_hits(md, RULES), ["Galgame批评"])

    def test_work_column_mentions_do_not_trip_the_guard(self):
        md = ("## 新作\n\n### ゆずソフト\n"
              "- 新作公开 [原文](https://x.com/a/status/1)\n"
              "\n## 作品情报\n\n### B站 · HIKARI-FIELD\n"
              "- [HIKARI-FIELD](https://www.bilibili.com/opus/1)：促销\n")
        self.assertEqual(bili.new_section_hits(md, RULES), [])

    def test_prose_mention_inside_new_is_not_a_structural_hit(self):
        # 「海外版由 HIKARI FIELD 发行」是合法的作品情报句，不是漏过闸门的行。
        md = ("## 新作\n\n### ゆずソフト\n"
              "- 海外版由 HIKARI FIELD 发行 [原文](https://x.com/a/status/1)\n")
        self.assertEqual(bili.new_section_hits(md, RULES), [])

    def test_missing_new_section_is_not_an_error(self):
        md = "## 作品情报\n\n### B站 · Galgame批评\n- 一条\n"
        self.assertEqual(bili.new_section_hits(md, RULES), [])


class RenderAndEditorTests(unittest.TestCase):
    def _data(self, lines: list[dict]) -> dict:
        return {"title": "Galgame 周报", "stage": "测试", "lead": "导语",
                "sections": [], "bilibili_lines": lines, "format": {}}

    def test_render_writes_only_the_columns_that_have_rows(self):
        lines = bili.build_lines(_corpus([
            _row("bilibili:0", "『X』发售日期公布"),
            _row("bilibili:1", "普通通知"),
        ]), RULES)
        md = render.render_markdown(self._data(lines), {})
        self.assertIn("## 作品情报", md)
        self.assertIn("### B站 · " + PUBLISHER, md)
        self.assertIn("#### 动态", md)
        self.assertNotIn("## 新作", md)
        self.assertNotIn("## B站动态", md)
        self.assertNotIn("## 业界动向", md)

    def test_deleting_a_bilibili_row_removes_its_column(self):
        lines = bili.build_lines(_corpus([
            _row("bilibili:0", "『X』发售日期公布"),
        ]), RULES)
        md = render.render_markdown(
            self._data(lines), {"deleted_items": ["bilibili:0"]})
        self.assertNotIn("## 作品情报", md)
        self.assertNotIn(URL, md)

    def test_filter_page_js_reads_the_same_bilibili_lines(self):
        self.assertIn("DATA.bilibili_lines", editor._JS)

    def test_material_lists_the_second_source_without_merging_it(self):
        corpus = _corpus([_row("bilibili:0", "一条")])
        text = "\n".join(bili.material_lines(corpus))
        self.assertIn("## 十、B 站动态正本", text)
        self.assertIn("bilibili:0", text)
        self.assertIn(URL, text)
        self.assertIn("互不合并", text)
        self.assertIn("本期窗口内没有 B 站动态正本",
                      "\n".join(bili.material_lines(_corpus([]))))


class HighlightTests(unittest.TestCase):
    """B 站组进了「新作」，但不能把 X 侧头条挤出 ≤70 字的亮点句。"""

    @staticmethod
    def _md() -> str:
        lines = ["## 新作", "", "### B站 · " + PUBLISHER, "", "#### 『一夜之后』", ""]
        lines += [f"- [{PUBLISHER}]({URL})：促销消息 {i}" for i in range(5)]
        lines += ["", "### AMUSE CRAFT", "", "#### 『X』", "",
                  "- 『X』明天包装版发售，秋叶原办免费配布会", "",
                  "## B站动态", "", "### B站 · " + PUBLISHER, "", "#### 动态", "",
                  f"- [{PUBLISHER}]({URL})：普通通知", ""]
        return "\n".join(lines)

    def test_bilibili_groups_are_not_used_as_highlight_subjects(self):
        md = self._md()
        text = highlight.build(md, {"brands": 2, "items": 7}, ["新作", "B站动态"])
        self.assertNotIn("B站 · ", text)
        self.assertIn("AMUSE CRAFT", text)
        self.assertLessEqual(len(text), highlight.LIMIT)

    def test_bilibili_rows_still_count_toward_the_column_total(self):
        text = highlight.build(self._md(), {"brands": 2, "items": 7},
                               ["新作", "B站动态"])
        self.assertIn("新作 6 条", text)

    def test_brand_prefix_comes_from_rules_not_a_second_hardcoded_copy(self):
        self.assertEqual(highlight.bili_brand_prefix(),
                         RULES["bilibili"]["brand_prefix"])

    def test_toc_includes_the_fourth_column(self):
        toc = highlight.build_toc(self._md())
        self.assertEqual([x["label"] for x in toc], ["新作", "B站动态"])
        self.assertEqual([x["id"] for x in toc], ["section-1", "section-2"])


class GroupingAndSummaryTests(unittest.TestCase):
    """2026-11-12 追加口径：同个账号的归到一起，合并后超过 150 字就概括。"""

    def _lines(self, *texts: str, publisher: str = PUBLISHER) -> list[dict]:
        return bili.build_lines(_corpus([
            _row(f"bilibili:{i}", text, url=f"https://www.bilibili.com/opus/{i}")
            for i, text in enumerate(texts)
        ]), RULES)

    def test_same_account_and_game_collapse_into_one_line(self):
        lines = self._lines("『X』发售日期公布", "『X』体验版公开", "『X』店铺特典公开")
        self.assertEqual(len(lines), 1)
        row = lines[0]
        self.assertEqual(row["count"], 3)
        self.assertEqual(row["keys"], ["bilibili:0", "bilibili:1", "bilibili:2"])
        self.assertTrue(row["text"].startswith("- [" + PUBLISHER + "]"))
        self.assertIn("（共 3 条）：", row["text"])
        self.assertEqual(row["text"].count("http"), 1)  # 只留首条原文链接

    def test_same_account_different_games_stay_apart(self):
        lines = self._lines("『X』发售日期公布", "『Y』体验版公开")
        self.assertEqual([x["glabel"] for x in lines], ["『X』", "『Y』"])
        self.assertTrue(all(x["count"] == 1 for x in lines))

    def test_short_merge_is_kept_verbatim(self):
        texts = ("『X』发售日期公布", "『X』体验版公开")
        row = self._lines(*texts)[0]
        self.assertFalse(row["summarized"])
        joined = " ".join(texts)
        self.assertEqual(row["text"].split("：", 1)[1], joined)
        self.assertLessEqual(bili.char_count(joined), 150)

    def test_long_merge_is_summarized_within_the_limit(self):
        texts = tuple(f"『X』第{i}条情报，" + "内容很长" * 40 for i in range(3))
        row = self._lines(*texts)[0]
        self.assertTrue(row["summarized"])
        body = row["text"].split("：", 1)[1]
        self.assertLessEqual(bili.char_count(body), 150)
        self.assertTrue(body.endswith("…"))

    def test_same_template_promos_become_one_clause_with_the_titles(self):
        texts = tuple(f"《作品{name}》官方中文版现正于官网商城促销热卖中！仅需{price}元即可入手！"
                      for name, price in zip("甲乙丙丁戊己", (30, 25, 51, 25, 22, 28)))
        row = self._lines(*texts)[0]
        body = row["text"].split("：", 1)[1]
        self.assertTrue(row["summarized"])
        self.assertIn("官方中文版现正于官网商城促销热卖中！", body)
        self.assertIn("（另：", body)
        self.assertIn("《作品乙》", body)
        self.assertEqual(body.count("促销热卖中"), 1)  # 六条同款只留一句
        self.assertLessEqual(bili.char_count(body), 150)

    def test_sentences_never_split_inside_a_title(self):
        self.assertEqual(bili._sentences("《A！B》发售决定！下一句"),
                         ["《A！B》发售决定！", "下一句"])
        self.assertEqual(bili._sentences("【通知！】明天见"), ["【通知！】明天见"])

    def test_clean_text_strips_hashtags_and_zero_width(self):
        out = bili.clean_text("\u200b正文 #GALGAME# #STEAM#", set(), RULES["brackets"])
        self.assertEqual(out, "正文")

    def test_summary_limit_comes_from_rules(self):
        self.assertEqual(RULES["bilibili"]["summary_limit"], bili.SUMMARY_LIMIT)
        texts = ("『X』" + "很长的正文" * 10,)
        tight = bili.summarize(texts, limit=30)
        self.assertTrue(tight[1])
        self.assertLessEqual(bili.char_count(tight[0]), 30)


if __name__ == "__main__":
    unittest.main()
