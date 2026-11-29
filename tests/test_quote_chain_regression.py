"""真实引用推 x:2125926674336481527 的全链路保真回归（2026-11-29）。

这条推文在审计里是「原始记录完整、下游全链路无产物」的反例。它没有被任何
已发布日报引用，所以测试用**真实原始记录 + 最小合成日报**重放索引链路，
不改仓库里的任何日报或切片数据。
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
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import daily_clauses as dc  # noqa: E402

ALIAS = "_weekly_root_quote_chain"
if ALIAS not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        ALIAS, ROOT / "weekly" / "__init__.py",
        submodule_search_locations=[str(ROOT / "weekly")],
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = package
    spec.loader.exec_module(package)

sg = importlib.import_module(ALIAS + ".source_grounding")
pipeline = importlib.import_module(ALIAS + ".pipeline")
config = importlib.import_module(ALIAS + ".config")
RULES = config.load_rules()

KEY = "x:2125926674336481527"
RAW_PATH = ROOT / "data" / "xreader" / "galgame" / "2026-11-26.jsonl"


class RealQuoteChainTests(unittest.TestCase):
    def _raw(self) -> dict:
        with RAW_PATH.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("identity_key") == KEY:
                    return rec
        self.skipTest(f"原始切片里找不到 {KEY}")

    def test_real_quote_survives_index_and_weekly_facts(self) -> None:
        raw = self._raw()
        md = raw.get("metadata") or {}
        self.assertTrue(md.get("is_quote"), "样本必须是真引用推")
        self.assertTrue(md.get("quoted_text"), "样本必须带结构化引用正文")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = root / "data" / "daily" / "261126-g"
            slices = root / "data" / "xreader" / "galgame"
            daily.mkdir(parents=True)
            slices.mkdir(parents=True)

            report = {
                "schema_version": 1,
                "issue": {"id": "261126-g", "status": "confirmed"},
                "description": "测试", "highlights": [], "works": [], "interactions": [],
                "people": [{
                    "handle": "Moepedia_net", "category": "info",
                    "summary": "林檎まつり的发售前 voice comment。", "sources": [KEY],
                }],
            }
            (daily / "report.json").write_text(
                json.dumps(report, ensure_ascii=False), encoding="utf-8")
            (slices / "2026-11-26.jsonl").write_text(
                json.dumps(raw, ensure_ascii=False) + "\n", encoding="utf-8")

            idx = dc.build_index(
                "261126-g", report, dc.SourceResolver(dc.issue_keys(report), root=root))
            ref = idx["source_refs"][KEY]

            # 索引层：原推正文与引用正文各存一份，不靠中文概括反推。
            self.assertEqual(raw["content"], ref["text"])
            self.assertEqual(md["quoted_text"], ref["quoted_text"])
            self.assertEqual(md["quoted_author"], ref["quoted_author"])
            self.assertEqual(md["quoted_tweet_id"], ref["quoted_tweet_id"])
            self.assertEqual(md["quoted_tweet_id"], ref["quote_of"])
            self.assertTrue(ref["is_quote"])
            self.assertEqual("raw_metadata", ref["quote_origin"])

            # 周报事实层：引用正文不进本推事实，但必须独立保留下来。
            enriched = dict(ref)
            enriched["origin_text"] = sg.primary_text(ref)
            enriched["origin_titles"] = sg.title_values(enriched["origin_text"])
            enriched["origin_quoted_text"] = sg.quoted_text(ref)
            corpus = {
                "schema_version": 1,
                "window": {"start": "2026-11-26", "end": "2026-11-26"},
                "issues": ["261126-g"],
                "indexed_issues": ["261126-g"], "prose_only_issues": [],
                "source_refs": {KEY: enriched},
                "candidates": [{
                    "clause_id": "261126-g/Moepedia_net#1", "issue": "261126-g",
                    "day": "2026-11-26", "handle": "Moepedia_net",
                    "group": "@Moepedia_net", "group_fallback": True,
                    "text": report["people"][0]["summary"],
                    "context": report["people"][0]["summary"],
                    "sources": [KEY], "precision": "row", "dedupe_key": KEY,
                }],
                "daily_rows": [], "titles": [], "original_titles": [],
                "chinese_titles": [], "stats": {},
            }
            result = pipeline.run(corpus, RULES)
            rec = result["records"][0]
            self.assertNotIn("11/27パッケージ版が発売", rec["source_text"])
            self.assertIn("11/27パッケージ版が発売", rec["source_quoted_text"])


if __name__ == "__main__":
    unittest.main()
