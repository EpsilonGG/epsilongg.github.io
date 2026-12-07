"""V2 日报流水线回归。

CI 里没有本地 out/，所有测试都用临时 root 造最小素材，不依赖工作台残留。
覆盖：基础索引、阶段依赖、两道闸门、装配上限、拒答分类/隔离、声优优先调度、
以及历史数据离线回放的确定性链路。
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

from v2 import (  # noqa: E402
    STAGES,
    STAGE_DEPENDENCIES,
    assemble,
    base_index,
    global_editor,
    kind_of_issue,
    priority,
    prompts,
    refusal,
    replay,
    stages,
    work_candidates,
)
from v2.config import Budget, is_sensitive  # noqa: E402


ISSUE = "990101"


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def fixture(root: Path, issue: str = ISSUE, *, gplus: bool = False) -> None:
    """造三份素材：all.json、generate.json、已发布正本。"""
    items = [
        {
            "key": "x:1",
            "account": "alice",
            "category": "seiyuu",
            "published_at": "2026-12-05T15:00:00+00:00",
            "kind": "post",
            "text": "新作『テストゲーム』を発表しました。",
            "url": "https://x.com/alice/status/1",
            "amplifiers": ["alice"],
            "low_value": False,
            "low_value_reason": "",
        },
        {
            "key": "x:2",
            "account": "bob",
            "category": "seiyuu",
            "published_at": "2026-12-05T15:10:00+00:00",
            "kind": "repost",
            "text": "RT @carol: 同人音声 FANZA 新作",
            "url": "https://x.com/bob/status/2",
            "amplifiers": ["bob", "carol"],
            "low_value": False,
            "low_value_reason": "",
        },
        {
            "key": "x:3",
            "account": "carol",
            "category": "seiyuu",
            "published_at": "2026-12-05T15:20:00+00:00",
            "kind": "post",
            "text": "いいね",
            "url": "https://x.com/carol/status/3",
            "amplifiers": ["carol"],
            "low_value": True,
            "low_value_reason": "简单反应",
        },
    ]
    _write(
        root / "out" / issue / "prompt" / "all.json",
        {
            "issue": issue,
            "category": "all",
            "prompt_version": 12,
            "input_hash": "sha256:test",
            "handles": ["alice", "bob", "carol"],
            "account_names": {"alice": "爱丽丝", "bob": "鲍勃", "carol": " Carol "},
            "previous_issues": [{"id": "990100", "description": "昨天的头条"}],
            "items": items,
        },
    )
    _write(
        root / "out" / f"{issue}.generate.json",
        {
            "schema_version": 1,
            "issue": {
                "id": issue,
                "published_at": "2026-12-06T00:10:00+09:00",
                "window": {
                    "start": "2026-12-05T00:00:00+09:00",
                    "end": "2026-12-06T00:00:00+09:00",
                },
            },
            "counts": {"items": 3, "accounts": 3, "late": 0, "skipped_duplicate": 0},
            "categories": [{"id": "seiyuu", "label": "声优", "handles": [], "items": items}],
            "interactions": [{"kind": "mention", "from": "alice", "to": "bob", "item": "x:1"}],
        },
    )
    _write(
        root / "data" / "daily" / issue / "report.json",
        {
            "schema_version": 1,
            "issue": {"id": issue, "status": "confirmed"},
            "counts": {"items": 3, "accounts": 3, "late": 0, "skipped_duplicate": 0},
            "description": "测试头条",
            "highlights": [{"text": "爱丽丝公布新作", "sources": ["x:1"]}],
            "interactions": [{"text": "爱丽丝与鲍勃交流", "sources": ["x:1"]}],
            "people": [
                {"handle": "alice", "summary": "公布新作", "sources": ["x:1"]},
                {"handle": "bob", "summary": "转发", "sources": ["x:2"]},
            ],
            "works": ["《テストゲーム》公布新作"],
        },
    )
    if gplus:
        _write(
            root / "src" / "config" / "gplus-roster.json",
            {
                "accounts": [
                    {"handle": "alice", "name": "爱丽丝", "group": "creator"},
                    {"handle": "bob", "name": "鲍勃", "group": "info"},
                ]
            },
        )


def add_second_alice_item(root: Path, issue: str = ISSUE) -> None:
    """fixture 里 alice 只有一条有效素材；补一条用来测同账号多组归并。"""
    path = root / "out" / issue / "prompt" / "all.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["items"].append(
        {
            "key": "x:4",
            "account": "alice",
            "category": payload["items"][0]["category"],
            "published_at": "2026-12-05T15:30:00+00:00",
            "kind": "post",
            "text": "补充了一条新消息。",
            "url": "https://x.com/alice/status/4",
            "amplifiers": ["alice"],
            "low_value": False,
            "low_value_reason": "",
        }
    )
    _write(path, payload)


def base_answers(root: Path, issue: str = ISSUE) -> None:
    _write(
        root / "out" / issue / "v2" / "answers" / "detailed-merged.json",
        {
            "groups": [
                {
                    "unit": "d-01",
                    "type": "account",
                    "key": "alice",
                    "summary": "爱丽丝公布新作",
                    "facts": ["新作『テストゲーム』"],
                    "item_ids": ["x:1", "x:3"],
                    "has_news_value": True,
                },
                {
                    "unit": "d-02",
                    "type": "account",
                    "key": "bob",
                    "summary": "鲍勃转发消息",
                    "facts": [],
                    "item_ids": ["x:2"],
                    "has_news_value": False,
                },
            ]
        },
    )
    _write(
        root / "out" / issue / "v2" / "answers" / "new_works-merged.json",
        {
            "works": [
                {
                    "title": "テストゲーム",
                    "status": "announced",
                    "publisher": "alice",
                    "date": "",
                    "people": [],
                    "summary": "首次公布",
                    "item_ids": ["x:1"],
                }
            ]
        },
    )
    # x:2 命中敏感标记；它已有的归纳来自历史正本，声明为人工审核复用。
    _write(
        root / "out" / issue / "v2" / "reviewed-reuse.json",
        {
            "issue": issue,
            "entries": [{"id": "x:2", "source": "published_report", "reviewed": True}],
        },
    )


def editorial_answers(root: Path, issue: str = ISSUE) -> None:
    _write(
        root / "out" / issue / "v2" / "answers" / "highlights-merged.json",
        {
            "summary": "测试头条",
            "headline": "爱丽丝公布新作",
            "highlights": [{"text": "爱丽丝公布新作", "sources": ["x:1"],
                            "base_ids": ["x:1"], "rank": "headline"}],
        },
    )
    _write(
        root / "out" / issue / "v2" / "answers" / "interactions-merged.json",
        {
            "interactions": [
                {
                    "topic": "新作讨论",
                    "participants": ["alice", "bob"],
                    "text": "两人围绕新作交流",
                    "why": "代表性",
                    "sources": ["x:1"],
                    "base_ids": ["x:1"],
                }
            ]
        },
    )
    _write(
        root / "out" / issue / "v2" / "answers" / "insights-merged.json",
        {"insights": [{"text": "跨账号关注新作", "sources": ["x:1"], "base_ids": ["x:1"]}]},
    )


class TestV2Primitives(unittest.TestCase):
    def test_stage_dependency_graph(self):
        self.assertEqual(STAGE_DEPENDENCIES["detailed"], ())
        self.assertEqual(STAGE_DEPENDENCIES["new_works"], ())
        self.assertEqual(STAGE_DEPENDENCIES["highlights"], ("detailed", "new_works"))
        self.assertEqual(STAGE_DEPENDENCIES["interactions"], ("detailed", "new_works"))
        self.assertEqual(STAGES, ("detailed", "new_works", "highlights", "interactions"))

    def test_kind_of_issue(self):
        self.assertEqual(kind_of_issue("261206"), "voice")
        self.assertEqual(kind_of_issue("261206-g"), "galgame")
        self.assertEqual(kind_of_issue("261206-gp"), "gplus")
        self.assertEqual(kind_of_issue("Gplus_020"), "gplus")

    def test_refusal_classification(self):
        self.assertEqual(refusal.classify("contentFilterNotice: true"), "content_filter")
        self.assertEqual(refusal.classify("This topic is outside the scope"), "content_filter")
        self.assertEqual(refusal.classify("maximum context length exceeded"), "context_overflow")
        self.assertEqual(refusal.classify("Expecting value: line 1"), "format_error")
        self.assertEqual(refusal.classify("read timeout"), "timeout")
        self.assertEqual(refusal.classify("something odd"), "unknown")

    def test_call_log_counts_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            refusal.record_call(ISSUE, "detailed", "d-01", root=root, status="failed",
                                failure_kind="content_filter", reason="blocked")
            refusal.record_call(ISSUE, "detailed", "d-01", attempt=2, root=root,
                                input_bytes=100, duration_s=1.5)
            report = refusal.call_report(ISSUE, root)
            self.assertEqual(report["calls"], 2)
            self.assertEqual(report["retry_calls"], 1)
            self.assertEqual(report["stages"]["detailed"]["failures"], 1)

    def test_generic_agent_refusal_records_suspected_cause(self):
        reason = "Sorry, I can't respond to this question."
        self.assertEqual(refusal.classify(reason), "agent_refusal")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            refusal.preflight(ISSUE, root)
            unit = next(
                r["detailed_unit"]
                for r in base_index.load(ISSUE, root)["rows"]
                if r["id"] == "x:2"
            )
            event = refusal.record_refusal(
                ISSUE, "detailed", unit, reason, agent_id="agent-x",
                input_bytes=900, duration_s=23.4, root=root,
            )
            self.assertEqual(event["failure_kind"], "agent_refusal")
            self.assertEqual(event["suspected_cause"], "content_filter")
            self.assertEqual(event["quarantined_rows"], ["x:2"])
            self.assertEqual(event["reason"], reason)
            report = refusal.call_report(ISSUE, root)
            self.assertEqual(report["refusal_events"], 1)
            self.assertEqual(report["suspected_causes"], {"content_filter": 1})

    def test_sensitive_raw_never_enters_base_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            plan = prompts.build(ISSUE, "detailed", root=root)
            quarantine = refusal.quarantine_ids(ISSUE, root)
            self.assertEqual(quarantine, {"x:2"})
            self.assertEqual(plan["quarantined_rows"], 1)
            payload = json.loads((root / plan["units"][0]["payload"]).read_text(encoding="utf-8"))
            all_rows = {
                row["id"]: row
                for unit in plan["units"]
                for row in json.loads((root / unit["payload"]).read_text(encoding="utf-8"))["rows"]
            }
            # reload 上面的 payload 变量保证结构已被落盘校验
            self.assertTrue(payload["row_ids"])
            row = all_rows["x:2"]
            self.assertTrue(row["quarantined"])
            self.assertNotIn("text", row)
            unit = next(u for u in plan["units"] if "x:2" in {
                r["id"] for r in json.loads((root / u["payload"]).read_text(encoding="utf-8"))["rows"]
            })
            md = (root / unit["prompt"]).read_text(encoding="utf-8")
            self.assertNotIn("同人音声", md)
            self.assertIn("quarantined", md)
            self.assertIn(
                "unresolved_ids",
                json.dumps(payload["output_schema"], ensure_ascii=False),
            )


class TestV2BaseIndex(unittest.TestCase):
    def test_build_is_traceable_and_dynamic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            index = base_index.build(ISSUE, root=root)
            self.assertEqual(index["counts"]["rows"], 3)
            self.assertEqual(base_index.verify(ISSUE, root), [])
            ids = {r["id"] for r in index["rows"]}
            self.assertEqual(ids, {"x:1", "x:2", "x:3"})
            for row in index["rows"]:
                self.assertTrue(row["source_url"])
                self.assertTrue(row["raw"])
            # x:2 命中同人音声标记，必须被隔离标记而不是静默丢弃
            row2 = next(r for r in index["rows"] if r["id"] == "x:2")
            self.assertIn("sensitive", row2["flags"])
            row1 = next(r for r in index["rows"] if r["id"] == "x:1")
            self.assertIn("テストゲーム", row1["works"])

    def test_unit_count_is_data_driven(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            a = base_index.build(ISSUE, root=root)
            # 再加一个账号，单元数应变化；不存在「固定 9 片」
            payload = json.loads((root / "out" / ISSUE / "prompt" / "all.json").read_text(encoding="utf-8"))
            payload["items"].append(
                {
                    "key": "x:4",
                    "account": "dave",
                    "category": "seiyuu",
                    "published_at": "2026-12-05T15:30:00+00:00",
                    "kind": "post",
                    "text": "别的事",
                    "url": "https://x.com/dave/status/4",
                    "amplifiers": ["dave"],
                    "low_value": False,
                }
            )
            _write(root / "out" / ISSUE / "prompt" / "all.json", payload)
            b = base_index.build(ISSUE, root=root)
            self.assertEqual(b["counts"]["rows"], 4)
            self.assertGreaterEqual(b["counts"]["detailed_units"], a["counts"]["detailed_units"])

    def test_oversized_work_group_is_split(self):
        # 单个作品 146KB 的问题必须有确定性解法，不能靠「单独成片」硬扛。
        rows = [
            {
                "id": f"x:{i}",
                "works": ["同じ作品"],
                "raw": {"text": "長い本文" * 8},
            }
            for i in range(12)
        ]
        assignment = base_index._pack_units(
            rows, "works", "w", Budget(max_bytes=240, max_rows=4, max_groups=20)
        )
        self.assertEqual(len(assignment), len(rows))
        self.assertGreater(len(set(assignment.values())), 2)
        # 每片仍不超过预算
        grouped: dict[str, list[dict]] = {}
        for row in rows:
            grouped.setdefault(assignment[row["id"]], []).append(row)
        for unit, members in grouped.items():
            size = len(json.dumps(members, ensure_ascii=False).encode("utf-8"))
            self.assertLessEqual(size, 240, unit)

    def test_gplus_source_from_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            issue = "261206-gp"
            path = root / "data" / "xreader" / "gplus" / "2026-12-06.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "identity_key": "x:9",
                        "source_id": "x",
                        "item_id": "9",
                        "publisher": "orig",
                        "canonical_url": "https://x.com/orig/status/9",
                        "published_at": "2026-12-05T02:00:00+00:00",
                        "content": "『新作』発表",
                        "metadata": {
                            "account": "viewer",
                            "is_retweet": True,
                            "retweeted_by": "viewer",
                            "author_name": "Original",
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
            index = base_index.build(issue, root=root)
            self.assertEqual(index["counts"]["rows"], 1)
            row = index["rows"][0]
            self.assertEqual(row["source_account"], "viewer")
            self.assertEqual(row["id"], "x:9")


class TestV2StageDependencies(unittest.TestCase):
    def test_editorial_prompts_blocked_before_base_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            plan1 = stages.plan(ISSUE, root)
            self.assertTrue(plan1["editorial_blocked"])
            self.assertEqual(plan1["counts"]["editorial_units"], 0)
            self.assertEqual(plan1["blocked_by"], ["detailed", "new_works"])

            base_answers(root)
            gate = stages.base_gate(ISSUE, root)
            self.assertTrue(gate["ok"], gate["problems"])
            plan2 = stages.plan(ISSUE, root)
            self.assertFalse(plan2["editorial_blocked"])
            self.assertGreater(plan2["counts"]["editorial_units"], 0)

    def test_reset_preserves_refusal_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            refusal.record_call(ISSUE, "detailed", "d-01", root=root, status="failed",
                                failure_kind="agent_refusal", reason="blocked")
            stages.reset(ISSUE, root)
            self.assertEqual(refusal.call_report(ISSUE, root)["calls"], 1)

    def test_base_gate_requires_quarantine_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            stages.plan(ISSUE, root)  # 出题时会生成隔离清单
            base_answers(root)
            (root / "out" / ISSUE / "v2" / "reviewed-reuse.json").unlink()
            gate = stages.base_gate(ISSUE, root)
            self.assertFalse(gate["ok"])
            self.assertTrue(any("quarantined" in p for p in gate["problems"]))

            # 隔离行交还 unresolved 后闸门通过，且不把原文重新送进归纳。
            path = root / "out" / ISSUE / "v2" / "answers" / "detailed-merged.json"
            answer = json.loads(path.read_text(encoding="utf-8"))
            for group in answer["groups"]:
                group["item_ids"] = [i for i in group["item_ids"] if i != "x:2"]
            answer["unresolved_ids"] = ["x:2"]
            path.write_text(json.dumps(answer, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            gate = stages.base_gate(ISSUE, root)
            self.assertTrue(gate["ok"], gate["problems"])
            self.assertEqual(gate["quarantined"], 1)
            self.assertEqual(gate["unresolved"], 1)

    def test_enrich_marks_non_new_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            stages.base_gate(ISSUE, root)
            enriched = base_index.load(ISSUE, root, enriched=True)
            by_id = {r["id"]: r for r in enriched["rows"]}
            self.assertTrue(by_id["x:1"]["is_new_work"])
            self.assertFalse(by_id["x:2"]["is_new_work"])
            self.assertTrue(by_id["x:1"]["has_interaction_value"])

    def test_editorial_gate_rejects_unknown_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            stages.base_gate(ISSUE, root)
            editorial_answers(root)
            path = root / "out" / ISSUE / "v2" / "answers" / "highlights-merged.json"
            bad = json.loads(path.read_text(encoding="utf-8"))
            bad["highlights"][0]["sources"] = ["x:does-not-exist"]
            _write(path, bad)
            result = stages.editorial_gate(ISSUE, root)
            self.assertFalse(result["ok"])
            self.assertTrue(any("unknown source" in p for p in result["problems"]))

    def test_empty_highlights_allowed_with_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            stages.base_gate(ISSUE, root)
            editorial_answers(root)
            path = root / "out" / ISSUE / "v2" / "answers" / "highlights-merged.json"
            empty = {"summary": "", "decision": "", "highlights": []}
            _write(path, empty)
            result = stages.editorial_gate(ISSUE, root)
            self.assertFalse(result["ok"])
            self.assertTrue(any("decision reason" in p for p in result["problems"]))
            empty["decision"] = "当天素材均为既有作品重复宣传，没有够格头条"
            _write(path, empty)
            self.assertTrue(stages.editorial_gate(ISSUE, root)["ok"])

    def test_merge_dedups_across_units_and_keeps_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            plan_dir = root / "out" / ISSUE / "v2" / "prompts"
            ans_dir = root / "out" / ISSUE / "v2" / "answers" / "highlights"
            _write(plan_dir / "highlights-plan.json", {"units": [{"unit": "G01"}, {"unit": "G02"}]})
            _write(
                ans_dir / "G01.json",
                {"summary": "副标题", "decision": "", "highlights": [{"text": "同一件事", "sources": ["x:1"]}]},
            )
            _write(
                ans_dir / "G02.json",
                {
                    "summary": "",
                    "decision": "本单元没有够格条目",
                    "highlights": [{"text": "同一件事！", "sources": ["x:1", "x:2"]}],
                },
            )
            merged = prompts.merge_answers(ISSUE, "highlights", root)
            self.assertEqual(len(merged["highlights"]), 1)
            self.assertEqual(merged["highlights"][0]["sources"], ["x:1", "x:2"])
            self.assertIn("没有够格", merged["decision"])
            self.assertEqual(merged["summary"], "副标题")

    def test_duplicate_metric_is_per_summary(self):
        self.assertGreater(stages.text_similarity("爱丽丝公布新作", "爱丽丝公布新作。"), 0.8)
        self.assertLess(stages.text_similarity("爱丽丝公布新作", "鲍勃明天参加活动"), 0.3)
        self.assertEqual(
            stages.duplicate_rate(
                [{"text": "爱丽丝公布新作"}], ["爱丽丝公布新作。", "鲍勃明天参加活动"]
            ),
            1.0,
        )
        self.assertEqual(
            stages.duplicate_rate([{"text": "爱丽丝公布新作"}], ["鲍勃明天参加活动"]), 0.0
        )

    def test_shared_rules_written_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            plan = prompts.build(ISSUE, "detailed", root)
            self.assertTrue(plan["unit_count"] >= 1)
            shared = root / plan["rules_path"]
            self.assertTrue(shared.exists())
            body = shared.read_text(encoding="utf-8")
            self.assertIn("详细栏目", body)
            # 每个单元只引用路径，不重复规则全文
            for unit in plan["units"]:
                md = (root / unit["prompt"]).read_text(encoding="utf-8")
                self.assertIn(plan["rules_path"], md)
                self.assertNotIn("硬性要求（详细栏目", md)


class TestV2Assembly(unittest.TestCase):
    def test_daily_answer_preserves_claims_and_caps_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            stages.base_gate(ISSUE, root)
            editorial_answers(root)
            stages.editorial_gate(ISSUE, root)
            answer = assemble.assemble_daily(ISSUE, root)
            self.assertEqual(answer["category"], "all")
            self.assertLessEqual(len(answer["works"]), assemble.MAX_WORKS)
            self.assertEqual(len(answer["highlights"]), 1)
            self.assertIn("【新作讨论】", answer["interactions"][0]["text"])
            self.assertTrue(all(p["sources"] for p in answer["people"]))
            self.assertTrue((root / "out" / ISSUE / "answer" / "all.json").exists())

    def test_gplus_field_order_and_empty_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root, gplus=True)
            base_index.build(ISSUE, "gplus", root)
            base_answers(root)
            stages.base_gate(ISSUE, root)
            editorial_answers(root)
            stages.editorial_gate(ISSUE, root)
            draft = assemble.assemble_gplus(ISSUE, "Gplus_900", root)
            self.assertEqual(draft["works"], [])
            person = next(iter(draft["people"]))
            self.assertEqual(
                list(person.keys()),
                ["handle", "name", "category", "summary", "via", "sources"],
            )
            self.assertEqual(draft["issue"]["window"]["start"], "2026-12-05T00:00:00+09:00")

    def test_multi_group_same_handle_keeps_every_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            add_second_alice_item(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            _write(
                root / "out" / ISSUE / "v2" / "answers" / "detailed-merged.json",
                {
                    "groups": [
                        {"unit": "d-01", "type": "theme", "key": "甲主题",
                         "summary": "甲内容", "item_ids": ["x:1"]},
                        {"unit": "d-01", "type": "theme", "key": "乙主题",
                         "summary": "乙内容", "item_ids": ["x:4"]},
                        {"unit": "d-02", "type": "account", "key": "bob",
                         "summary": "鲍勃转发", "item_ids": ["x:2"]},
                    ]
                },
            )
            stages.base_gate(ISSUE, root)
            editorial_answers(root)
            answer = assemble.assemble_daily(ISSUE, root)
            alice = next(p for p in answer["people"] if p["handle"] == "alice")
            self.assertEqual(alice["sources"], ["x:1", "x:4"])
            self.assertIn("甲内容", alice["summary"])
            self.assertIn("乙内容", alice["summary"])
            self.assertIn("①", alice["summary"])
            self.assertIn("②", alice["summary"])
            self.assertNotIn("等", alice["summary"])
            warns = json.loads(
                (root / "out" / ISSUE / "v2" / "assembled" / "warnings.json").read_text(encoding="utf-8")
            )["warnings"]
            self.assertTrue(any("merged" in w for w in warns))

    def test_gplus_multi_group_same_handle_keeps_every_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root, gplus=True)
            add_second_alice_item(root)
            base_index.build(ISSUE, "gplus", root)
            base_answers(root)
            _write(
                root / "out" / ISSUE / "v2" / "answers" / "detailed-merged.json",
                {
                    "groups": [
                        {"unit": "d-01", "type": "theme", "key": "甲主题",
                         "summary": "甲内容", "item_ids": ["x:1"]},
                        {"unit": "d-01", "type": "theme", "key": "乙主题",
                         "summary": "乙内容", "item_ids": ["x:4"]},
                        {"unit": "d-02", "type": "account", "key": "bob",
                         "summary": "鲍勃转发", "item_ids": ["x:2"]},
                    ]
                },
            )
            stages.base_gate(ISSUE, root)
            editorial_answers(root)
            draft = assemble.assemble_gplus(ISSUE, "Gplus_901", root)
            alice = next(p for p in draft["people"] if p["handle"] == "alice")
            self.assertEqual(alice["sources"], ["x:1", "x:4"])
            self.assertIn("甲内容", alice["summary"])
            self.assertIn("乙内容", alice["summary"])
            self.assertIn("①", alice["summary"])
            self.assertIn("②", alice["summary"])
            self.assertNotIn("等", alice["summary"])
            self.assertEqual(
                list(alice.keys()),
                ["handle", "name", "category", "summary", "via", "sources"],
            )

    def test_sixteen_item_summaries_are_all_kept_without_compression(self):
        parts = [f"第{i}条素材的简要内容" for i in range(1, 17)]
        summary = assemble._combine_summaries(parts)
        for part in parts:
            self.assertIn(part, summary)
        self.assertIn("①", summary)
        self.assertIn("⑯", summary)
        self.assertNotIn("等", summary)
        self.assertNotIn("…", summary)
        self.assertGreater(len(summary), 16 * 10)

    def test_merged_groups_restore_roster_handle_case(self):
        # 声优 / Galgame 名单里有 KAMiSiRO_cast 这类大小写，判卷按原样匹配。
        base = {"rows": [{"id": "x:1"}, {"id": "x:2"}]}
        groups = [
            {"key": "alice", "summary": "第一条", "item_ids": ["x:1"]},
            {"key": "ALICE", "summary": "第二条", "item_ids": ["x:2"]},
        ]
        merged = assemble.merged_groups(groups, base, {"Alice": "爱丽丝"})
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["handle"], "Alice")
        self.assertEqual(merged[0]["sources"], ["x:1", "x:2"])
        self.assertIn("第一条", merged[0]["summary"])
        self.assertIn("第二条", merged[0]["summary"])


class TestV2Priority(unittest.TestCase):
    def test_voice_first_and_independent_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = priority.build(
                "2026-12-06",
                {"voice": "261206", "galgame": "261206-g", "gplus": "Gplus_020"},
                root,
            )
            self.assertEqual(priority.check(manifest), [])
            self.assertEqual(manifest["phases"][0]["kind"], "voice")
            ok, blockers = priority.can_start(manifest, "galgame")
            self.assertFalse(ok)
            self.assertTrue(any("voice.publish" in b for b in blockers))
            # 声优内容完成不等于发布完成，不能提前解锁后续版别。
            manifest = priority.mark_gate("2026-12-06", "voice", "content", root=root)
            ok, _ = priority.can_start(manifest, "galgame")
            self.assertFalse(ok)
            manifest = priority.mark_gate("2026-12-06", "voice", "publish", root=root)
            ok, blockers = priority.can_start(manifest, "galgame")
            self.assertTrue(ok, blockers)

    def test_voice_recovery_is_publish_only(self):
        self.assertIn("只重跑 finalize/image/publish", priority.RECOVERY["voice"])
        self.assertIn("四个栏目不重新生成", priority.RECOVERY["voice"])


class TestV2Replay(unittest.TestCase):
    def test_replay_enforces_dependency_and_preserves_claims(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            result = replay.replay(ISSUE, root)
            self.assertTrue(result["dependency_enforced"])
            self.assertTrue(result["base_gate"]["ok"])
            # 回放是历史审核复用，不能通过生产闸门，也不能伪装成主编稿。
            self.assertEqual(result["mode"], "historical_reuse")
            self.assertFalse(result["production_ready"])
            self.assertFalse(result["editorial_gate"]["ok"])
            self.assertFalse(result["final_check"])
            self.assertEqual(result["quality"]["claim_coverage"], 1.0)
            self.assertTrue(result["quality"]["all_sources_traceable"])
            self.assertLessEqual(result["quality"]["new_works"], 24)


class TestV2GlobalEditor(unittest.TestCase):
    def test_unlisted_sensitive_raw_never_reaches_editor_prompt(self):
        """拒答根因回归：标记表没列的露骨词也不能靠标记表漏进主编题面。"""
        marker = "おしっこ"  # 不在标记表里，专门验证结构性抽走原文，不靠标记表兜底
        self.assertFalse(is_sensitive(marker))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            all_path = root / "out" / ISSUE / "prompt" / "all.json"
            payload = json.loads(all_path.read_text(encoding="utf-8"))
            payload["items"][0]["text"] = (
                "新作『テストゲーム』を発表しました。声優様" + marker + "の時間です♡"
            )
            _write(all_path, payload)
            base_index.build(ISSUE, root=root)
            candidates = work_candidates.build(ISSUE, root)
            self.assertTrue(
                any(marker in " ".join(c.get("evidence") or [])
                    for c in candidates["candidates"] + candidates["pending"])
            )
            base_answers(root)
            gate = stages.base_gate(ISSUE, root)
            self.assertTrue(gate["ok"], gate["problems"])

            editor_input = global_editor.build_input(ISSUE, root)
            self.assertNotIn(marker, json.dumps(editor_input, ensure_ascii=False))
            for item in editor_input["work_candidates"] + editor_input["pending_works"]:
                self.assertTrue(item.get("raw_withheld"))
                self.assertNotIn("evidence", item)
            for item in editor_input["ambiguous_items"]:
                self.assertTrue(item.get("raw_withheld"))
                self.assertNotIn("excerpt", item)

            descriptor = global_editor.build_prompt(ISSUE, root)
            md = (root / descriptor["prompt"]).read_text(encoding="utf-8")
            self.assertNotIn(marker, md)
            self.assertIn("raw_withheld", md)

    def test_explicit_candidate_title_is_dropped_from_editor_input(self):
        """候选标题同样来自原文：露骨题名不能靠「只查 evidence」漏进主编题面。"""
        self.assertTrue(is_sensitive("逆NTR"))
        kept = global_editor._clean([
            {"title": "悪いお姉さんに逆NTRされる56分♡", "source_ids": ["x:1"]},
            {"title": "テストゲーム", "source_ids": ["x:2"]},
        ])
        self.assertEqual([c["title"] for c in kept], ["テストゲーム"])

    def test_quarantined_summary_never_reaches_editorial_prompt(self):
        """精选层同样不读隔离行，即使归纳结果里混进了敏感表述。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            refusal.preflight(ISSUE, root)
            self.assertIn("x:2", refusal.quarantine_ids(ISSUE, root))
            base_answers(root)
            gate = stages.base_gate(ISSUE, root)
            self.assertTrue(gate["ok"], gate["problems"])

            enriched_path = root / "out" / ISSUE / "v2" / "enriched-index.json"
            enriched = json.loads(enriched_path.read_text(encoding="utf-8"))
            for row in enriched["rows"]:
                if row["id"] == "x:2":
                    row["summary"] = "同人音声 FANZA 露骨摘要"
            _write(enriched_path, enriched)

            editor_input = global_editor.build_input(ISSUE, root)
            self.assertNotIn("露骨摘要", json.dumps(editor_input, ensure_ascii=False))
            self.assertIn("x:2", editor_input["unresolved_ids"])
            descriptor = global_editor.build_prompt(ISSUE, root)
            md = (root / descriptor["prompt"]).read_text(encoding="utf-8")
            self.assertNotIn("露骨摘要", md)

            compacted = prompts._compact_row(
                {"id": "x:2", "source_account": "bob", "source_url": "u",
                 "published_at": "t", "summary": "同人音声 FANZA 露骨摘要",
                 "works": ["露骨作品"], "flags": []},
                editorial=True, quarantined={"x:2"},
            )
            self.assertTrue(compacted["quarantined"])
            self.assertNotIn("summary", compacted)
            self.assertNotIn("works", compacted)

    def test_candidates_are_structured_and_unconfirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            payload = work_candidates.build(ISSUE, root)
            self.assertTrue(any(c["title"] == "テストゲーム" for c in payload["candidates"]))
            answer = json.loads(
                (root / "out" / ISSUE / "v2" / "answers" / "new_works" / "GLOBAL.json").read_text(encoding="utf-8")
            )
            self.assertEqual(answer["provenance"], "program")
            self.assertFalse(answer["works"][0]["editor_confirmed"])
            self.assertIn("source_ids", answer["works"][0])

    def test_one_global_editor_answer_splits_into_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            stages.base_gate(ISSUE, root)
            editor_input = global_editor.build_input(ISSUE, root)
            self.assertIn("detailed_groups", editor_input)
            self.assertIn("work_candidates", editor_input)
            answer = {
                "summary": "爱丽丝公布新作",
                "headline": "爱丽丝公布新作",
                "decision": "当天以此为新作头条，其余降级",
                "works": [{
                    "title": "テストゲーム", "status": "announced",
                    "publisher": "alice", "date": "", "people": [],
                    "summary": "首次公布", "item_ids": ["x:1"],
                    "evidence": ["新作『テストゲーム』"], "confidence": "high",
                }],
                "highlights": [{
                    "text": "爱丽丝公布新作，值得关注", "sources": ["x:1"],
                    "base_ids": ["x:1"], "rank": "headline",
                }],
                "insights": [{"text": "跨账号关注新作", "sources": ["x:1"], "base_ids": ["x:1"]}],
                "interactions": [{
                    "topic": "新作讨论", "participants": ["alice"],
                    "text": "围绕新作交流", "why": "代表性",
                    "sources": ["x:1"], "base_ids": ["x:1"],
                }],
            }
            meta = global_editor.apply_answer(ISSUE, answer, root)
            self.assertEqual(meta["provenance"], "model")
            gate = stages.editorial_gate(ISSUE, root)
            self.assertTrue(gate["ok"], gate["problems"])
            self.assertTrue(gate["production_ready"])
            self.assertTrue(stages.check(ISSUE, root)["ok"])

    def test_gate_rejects_unconfirmed_program_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            stages.base_gate(ISSUE, root)
            work_candidates.build(ISSUE, root)
            editorial_answers(root)
            gate = stages.editorial_gate(ISSUE, root)
            self.assertFalse(gate["ok"])
            self.assertTrue(any("unconfirmed program" in p for p in gate["problems"]))

    def test_local_repair_keeps_other_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            base_index.build(ISSUE, root=root)
            base_answers(root)
            editorial_answers(root)
            before = json.loads(
                (root / "out" / ISSUE / "v2" / "answers" / "interactions-merged.json").read_text(encoding="utf-8")
            )
            stages.local_repair(ISSUE, "highlights", {
                "summary": "修复后的头条", "headline": "修复后的头条",
                "decision": "局部修复", "highlights": [],
            }, root)
            after = json.loads(
                (root / "out" / ISSUE / "v2" / "answers" / "interactions-merged.json").read_text(encoding="utf-8")
            )
            self.assertEqual(before, after)


class RootEntrypointTest(unittest.TestCase):
    """文档与自动化都在仓库根目录执行，入口必须能从根目录直接跑。"""

    def test_help_runs_from_repo_root(self):
        import subprocess

        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "daily_v2.py"), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("base", proc.stdout)


if __name__ == "__main__":
    unittest.main()
