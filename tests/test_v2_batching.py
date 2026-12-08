"""受控并发批次边界与断点恢复测试。"""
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

from tests.test_v2_pipeline import ISSUE, fixture  # noqa: E402
from v2 import batching, base_index, prompts, stages  # noqa: E402


class BatchingTest(unittest.TestCase):
    def test_batches_are_bounded_and_skip_completed_units(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            stages.init(ISSUE, root)
            units = [
                {"stage": "detailed", "unit": f"d-{i:02d}", "prompt": "", "payload": "",
                 "rows": 1, "bytes": 100, "depends_on": [], "status": "pending"}
                for i in range(1, 6)
            ]
            dispatch = {
                "format": "epsilongg.v2.dispatch/1", "issue": ISSUE, "kind": "voice",
                "prompt_version": 2, "generated_at": "", "editorial_blocked": True,
                "blocked_by": ["detailed", "new_works"], "units": units,
                "counts": {"units": len(units)},
            }
            (root / "out" / ISSUE / "v2" / "dispatch.json").write_text(
                json.dumps(dispatch), encoding="utf-8", newline="\n")
            done_unit = units[0]
            answer = prompts.answer_path(ISSUE, "detailed", done_unit["unit"], root)
            answer.parent.mkdir(parents=True, exist_ok=True)
            answer.write_text(json.dumps({"groups": []}), encoding="utf-8", newline="\n")
            stages.mark(ISSUE, "detailed", done_unit["unit"], stages.STATUS_DONE, root)

            payload = batching.build(ISSUE, root, max_concurrency=2)
            pending = [u["unit"] for b in payload["batches"] for u in b["units"]]
            self.assertNotIn(done_unit["unit"], pending)
            self.assertEqual([done_unit["unit"]], [u["unit"] for u in payload["skipped_done"]])
            self.assertTrue(all(len(b["units"]) <= 2 for b in payload["batches"]))
            self.assertEqual(
                sum(len(b["units"]) for b in payload["batches"]),
                len(units) - 1,
            )
            self.assertTrue(all("answer" in u for b in payload["batches"] for u in b["units"]))

    def test_merge_requires_every_unit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            # 只写一个单元答案，merge 必须拒绝——并发再高也不能提前合并。
            plan = {
                "issue": ISSUE, "stage": "detailed", "units": [
                    {"unit": "d-01"}, {"unit": "d-02"},
                ],
            }
            (root / "out" / ISSUE / "v2" / "prompts").mkdir(parents=True, exist_ok=True)
            (root / "out" / ISSUE / "v2" / "prompts" / "detailed-plan.json").write_text(
                json.dumps(plan), encoding="utf-8", newline="\n")
            first = "d-01"
            answer = prompts.answer_path(ISSUE, "detailed", first, root)
            answer.parent.mkdir(parents=True, exist_ok=True)
            answer.write_text(json.dumps({"groups": []}), encoding="utf-8", newline="\n")
            with self.assertRaises(Exception):
                prompts.merge_answers(ISSUE, "detailed", root)


if __name__ == "__main__":
    unittest.main()
