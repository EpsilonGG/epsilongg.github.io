"""部署状态查询的纯函数与状态驱动等待测试（不发网络请求）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import deploy_status  # noqa: E402


class DeployStatusTest(unittest.TestCase):
    def test_runs_url_uses_head_sha_filter(self) -> None:
        url = deploy_status.runs_url("fcf4ead")
        self.assertIn("head_sha=fcf4ead", url)
        self.assertIn("actions/runs", url)

    def test_select_run_prefers_latest(self) -> None:
        payload = {"workflow_runs": [
            {"id": 2, "status": "in_progress", "conclusion": None},
            {"id": 1, "status": "completed", "conclusion": "failure"},
        ]}
        self.assertEqual(2, deploy_status.status_of(deploy_status.select_run(payload))["id"])
        self.assertEqual("not_found", deploy_status.status_of(None)["status"])

    def test_wait_stops_on_completed_without_fixed_sleep(self) -> None:
        responses = [
            {"workflow_runs": [{"id": 7, "status": "in_progress", "conclusion": None}]},
            {"workflow_runs": [{"id": 7, "status": "completed", "conclusion": "success"}]},
        ]
        with mock.patch.object(deploy_status, "api_get", side_effect=responses) as get, \
             mock.patch.object(deploy_status.time, "sleep") as sleep:
            result = deploy_status.wait_for("abc", "token", timeout=60, interval=5)
        self.assertEqual("completed", result["status"])
        self.assertEqual("success", result["conclusion"])
        self.assertEqual(2, get.call_count)
        sleep.assert_called_once_with(5)


if __name__ == "__main__":
    unittest.main()
