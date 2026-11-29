"""分句级出处贯通回归（2026-11-29，Phase 2）。

L0-b 的可选 `people[].clauses` 必须一路带到筛选页：
answer → out/clauses 索引 → weekly corpus → pipeline record → review_pool。
中途任何一层把分句 sources 拍平成整行 union，都属于信息丢失。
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

# 与 test_weekly_review_pool.py 同一套 alias 手法，避免 weekly 包名和 stdlib 冲突。
ALIAS = "_weekly_root_clause_precision"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, ROOT / "weekly" / "__init__.py",
        submodule_search_locations=[str(ROOT / "weekly")],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

import scripts.daily_clauses as dc  # noqa: E402

corpus = importlib.import_module(ALIAS + ".corpus")
config = importlib.import_module(ALIAS + ".config")
pipeline = importlib.import_module(ALIAS + ".pipeline")
render = importlib.import_module(ALIAS + ".render")

ISSUE = "261123-g"
DAY = "2026-11-23"
SUMMARY = "业界销量排行公布。新作『テストゲーム』的发售日公开。"


def _slice_line(key: str, text: str) -> str:
    return json.dumps({
        "identity_key": key, "content": text, "publisher": "Moepedia_net",
        "canonical_url": f"https://x.com/Moepedia_net/status/{key.split(':')[-1]}",
        "published_at": "2026-11-23T00:00:00+00:00",
        "metadata": {"account": "Moepedia_net", "author_name": "Moepedia",
                     "is_retweet": False, "retweeted_by": None,
                     "is_reply": False, "is_quote": False, "quoted_tweet_id": None},
    }, ensure_ascii=False)


class ClausePrecisionChainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        daily = self.root / "data" / "daily" / ISSUE
        xreader = self.root / "data" / "xreader" / "galgame"
        out = self.root / "out" / "clauses"
        for path in (daily, xreader, out):
            path.mkdir(parents=True, exist_ok=True)

        report = {
            "issue": {"id": ISSUE, "published_at": "2026-11-23T12:00:00+09:00"},
            "description": "",
            "people": [{"handle": "Moepedia_net", "summary": SUMMARY,
                        "sources": ["x:1", "x:2"], "category": "manufacturer"}],
            "works": [], "highlights": [], "interactions": [],
        }
        self.report = report
        (daily / "report.json").write_text(
            json.dumps(report, ensure_ascii=False), encoding="utf-8")
        (xreader / f"{DAY}.jsonl").write_text(
            _slice_line("x:1", "業界の销量ランキングを公開しました。") + "\n"
            + _slice_line("x:2", "新作『テストゲーム』の発売日が公開されました。") + "\n",
            encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_clause_sources_survive_answer_to_review_pool(self) -> None:
        parts = dc.split_clauses(SUMMARY)
        self.assertEqual(2, len(parts))

        # ① answer 的 L0-b 分句 → 索引
        answer = {"Moepedia_net": {"clauses": [
            {"text": parts[0], "sources": ["x:1"]},
            {"text": parts[1], "sources": ["x:2"]},
        ], "origin": "all.json"}}
        resolver = dc.SourceResolver(dc.issue_keys(self.report), root=self.root)
        index = dc.build_index(ISSUE, self.report, resolver, answer)
        self.assertEqual(["clause", "clause"],
                         [c["precision"] for c in index["people"][0]["clauses"]])
        self.assertEqual([["x:1"], ["x:2"]],
                         [c["sources"] for c in index["people"][0]["clauses"]])
        (self.root / "out" / "clauses" / f"{ISSUE}.json").write_text(
            json.dumps(index, ensure_ascii=False), encoding="utf-8")

        # ② 索引 → weekly corpus（只换路径，不改实现）
        original_daily, original_clauses = corpus.DAILY, corpus.CLAUSES
        try:
            corpus.DAILY = self.root / "data" / "daily"
            corpus.CLAUSES = self.root / "out" / "clauses"
            data = corpus.build()
        finally:
            corpus.DAILY, corpus.CLAUSES = original_daily, original_clauses

        self.assertEqual(["clause", "clause"],
                         [c["precision"] for c in data["candidates"]])
        self.assertEqual([["x:1"], ["x:2"]],
                         [c["sources"] for c in data["candidates"]])

        # ③ corpus → pipeline → review_pool
        rules = config.load_rules()
        result = pipeline.run(data, rules)
        rec = result["records"][0]
        self.assertEqual([["x:1"], ["x:2"]],
                         [c["sources"] for c in rec["candidates"]])
        self.assertEqual(2, result["stats"]["precision"]["clause"])
        self.assertEqual(1, result["stats"]["clause_sourced_records"])

        pool = render.build_review_pool(result)
        self.assertEqual([["x:1"], ["x:2"]],
                         [c["sources"] for c in pool[0]["clauses"]])
        self.assertEqual(["clause", "clause"],
                         [c["precision"] for c in pool[0]["clauses"]])


if __name__ == "__main__":
    unittest.main()
