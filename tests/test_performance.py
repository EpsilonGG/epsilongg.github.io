"""performance.json 的阶段字段与跨期对比测试。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import performance  # noqa: E402


class PerformanceTest(unittest.TestCase):
    def test_baseline_records_are_complete_and_consistent(self) -> None:
        payload = json.loads((ROOT / "performance.json").read_text(encoding="utf-8"))
        self.assertEqual(10723, payload["baseline"]["total_duration_s"])
        self.assertEqual(
            payload["baseline"]["total_duration_s"],
            sum(r["total_duration_s"] for r in payload["records"]),
        )
        for record in payload["records"]:
            for field in ("issue_id", "start_time", "end_time", "stage_durations_s",
                          "model_calls", "concurrency", "retry_count", "failure_count"):
                self.assertIn(field, record)
            self.assertEqual(record["total_duration_s"], record["stage_sum_s"])

    def test_summarize_groups_three_editions(self) -> None:
        payload = json.loads((ROOT / "performance.json").read_text(encoding="utf-8"))
        summary = performance.summarize(payload["records"])
        self.assertEqual(3, summary["runs"])
        self.assertEqual([1, 1, 1], [v["runs"] for v in summary["by_kind"].values()])
        self.assertEqual(10723, summary["total_duration_s"])

    def test_build_record_computes_total(self) -> None:
        record = performance.build_record(
            "990101",
            start_time="2026-12-07T23:00:00+08:00",
            end_time="2026-12-07T23:01:30+08:00",
            stage_durations={"a": 60, "b": 30},
        )
        self.assertEqual(90, record["total_duration_s"])
        self.assertIsNone(record["token_usage"])


if __name__ == "__main__":
    unittest.main()
