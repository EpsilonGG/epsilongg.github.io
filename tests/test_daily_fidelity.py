"""事实保真第二轮判卷回归（2026-11-29 三次事故）。

覆盖：
* 英语 "Wishlist the game on Steam" → 「开放Steam愿望单」（请求改事实）；
* 韩语原句被写成「用韩语发同一条活动」（元描述代替翻译）；
* `Ayumi.` 被替换成读音相近的 `歩サラ`（人名误认）；
* 可选 `people[].clauses` 的结构闸门与人工复核队列落盘。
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

from daily.roster import Roster  # noqa: E402
from daily.validate import (  # noqa: E402
    ValidationError, check_clause_sources, fidelity_flags, validate_answer,
    write_fidelity_review,
)

ROSTER = {
    "schema_version": 1,
    "categories": [{"id": "seiyuu", "label": "声优"}],
    "accounts": [
        {"handle": "ringo", "name": "林檎まつり", "category": "seiyuu", "role": "main"},
        {"handle": "ayumi_sarah", "name": "歩サラ", "category": "seiyuu", "role": "main"},
        {"handle": "akaero", "name": "akaeroCore", "category": "seiyuu", "role": "main"},
    ],
}


def _roster(root: Path) -> Roster:
    p = root / "roster.json"
    p.write_text(json.dumps(ROSTER, ensure_ascii=False), encoding="utf-8")
    return Roster.load(p, kind="voice")


def _answer(text: str, key: str = "x:1", handle: str = "ringo") -> dict:
    return {
        "category": "all", "summary": text,
        "highlights": [{"text": text, "sources": [key]}],
        "interactions": [],
        "people": [{"handle": handle, "summary": text, "sources": [key]}],
    }


class FidelityFlagTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.roster = _roster(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def codes(self, answer: dict, source: str) -> set[str]:
        return {f["code"] for f in fidelity_flags(answer, {"x:1": source}, self.roster)}

    def test_request_is_not_completed_fact(self):
        src = "2 weeks left to join our giveaway. Each winner gets a Steam Key. Wishlist the game on Steam"
        self.assertIn("request_as_fact", self.codes(_answer("akaeroCore开放Steam愿望单。"), src))

    def test_meta_description_is_flagged(self):
        src = "눈을 떠보니 옆에 낯선 미소녀가 누워 있다니… 게임 코드 + DLsite 포인트 2,000P 추첨"
        self.assertIn("meta_description",
                      self.codes(_answer("用韩语发同一条活动，抽游戏序号与2000点。", handle="akaero"), src))

    def test_ayumi_person_substitution(self):
        src = "北見六花がAyumi.の歌手デビュー22周年を祝う"
        self.assertIn("person_substitution",
                      self.codes(_answer("北見六花庆祝歩サラ出道22周年。"), src))

    def test_negation_loss(self):
        src = "本作はパッケージ版ではなくダウンロード版のみの発売です"
        self.assertIn("negation_loss", self.codes(_answer("本作发售パッケージ版。"), src))

    def test_date_drift(self):
        src = "2026年11月27日パッケージ版が発売だよ"
        self.assertIn("date_drift", self.codes(_answer("游戏将于2026年11月28日发售。"), src))

    def test_clean_sentence_has_no_flags(self):
        src = "『テスト』の発売は2026年11月27日です。"
        self.assertEqual(set(), self.codes(_answer("『テスト』将于2026年11月27日发售。"), src))


class ClauseGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.roster = _roster(self.root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_clauses_must_be_lossless_and_subset(self):
        answer = _answer("甲，乙。")
        answer["people"][0]["clauses"] = [{"text": "甲，", "sources": ["x:1"]},
                                          {"text": "乙。", "sources": ["x:1"]}]
        self.assertEqual([], check_clause_sources(answer))
        answer["people"][0]["clauses"][1]["sources"] = ["x:999"]
        self.assertTrue(check_clause_sources(answer))
        answer["people"][0]["clauses"][1]["sources"] = ["x:1"]
        answer["people"][0]["clauses"][1]["text"] = "乙"
        self.assertTrue(check_clause_sources(answer), "拼接不回原句必须拦下")

    def test_validate_writes_review_queue_and_hard_rejects_bad_clauses(self):
        sink = self.root / "fidelity-review.json"
        answer = _answer("akaeroCore开放Steam愿望单。", handle="akaero")
        validate_answer(answer, roster=self.roster, known_keys={"x:1"}, handles={"akaero"},
                        source_texts={"x:1": "Wishlist the game on Steam"},
                        review_sink=sink, issue="261127-g")
        payload = json.loads(sink.read_text(encoding="utf-8"))
        self.assertEqual("pending_review", payload["status"])
        self.assertTrue(any(f["code"] == "request_as_fact" for f in payload["flags"]))

        bad = _answer("测试句。")
        bad["people"][0]["clauses"] = [{"text": "测试句", "sources": ["x:1"]}]
        with self.assertRaises(ValidationError):
            validate_answer(bad, roster=self.roster, known_keys={"x:1"}, handles={"ringo"},
                            source_texts={"x:1": "テストです。"}, review_sink=sink)
        write_fidelity_review(sink, [], "261128-g")
        self.assertEqual("clean", json.loads(sink.read_text(encoding="utf-8"))["status"])


if __name__ == "__main__":
    unittest.main()
