"""部署状态查询的纯函数与状态驱动等待测试（不发网络请求）。"""
from __future__ import annotations

import subprocess
import sys
import unittest
import urllib.error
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

    def test_short_sha_is_resolved_to_full_commit(self) -> None:
        full = "e3a039388d140d9e3d36918ff3005e08809af11e"
        done = subprocess.CompletedProcess(args=[], returncode=0, stdout=full + "\n", stderr="")
        with mock.patch.object(deploy_status.subprocess, "run", return_value=done) as run:
            self.assertEqual(full, deploy_status.resolve_sha("e3a0393"))
        self.assertIn("rev-parse", run.call_args.args[0])

    def test_unresolvable_sha_is_passed_through(self) -> None:
        failed = subprocess.CompletedProcess(args=[], returncode=128, stdout="", stderr="bad revision")
        with mock.patch.object(deploy_status.subprocess, "run", return_value=failed):
            self.assertEqual("main", deploy_status.resolve_sha("main"))

    def test_api_get_honors_proxy_and_retries_direct_on_connection_error(self) -> None:
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"workflow_runs": []}'

        proxied = mock.Mock()
        proxied.open.side_effect = urllib.error.URLError("CONNECT 502")
        direct = mock.Mock()
        direct.open.return_value = Response()
        with mock.patch.object(deploy_status, "_opener", side_effect=[proxied, direct]) as opener:
            self.assertEqual({"workflow_runs": []},
                             deploy_status.api_get("https://api.github.com/x", "token", proxy="http://127.0.0.1:7897"))
        self.assertEqual([mock.call("http://127.0.0.1:7897"), mock.call(None)], opener.call_args_list)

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
