import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import daily_prepare


class PullProxyTests(unittest.TestCase):
    def test_daily_proxy_overrides_ambient_internal_proxy(self):
        with tempfile.TemporaryDirectory() as tmp:
            xreader = Path(tmp)
            (xreader / ".git").mkdir()
            seen = {}

            def fake_run(cmd, **kwargs):
                seen["cmd"] = cmd
                seen["env"] = kwargs["env"]
                return mock.Mock(returncode=0, stdout="", stderr="")

            env = {
                **os.environ,
                "https_proxy": "http://127.0.0.1:56083",
                "http_proxy": "http://127.0.0.1:56083",
                "DAILY_PROXY": "http://127.0.0.1:7897",
            }
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(daily_prepare.subprocess, "run", side_effect=fake_run):
                self.assertEqual(0, daily_prepare.pull(xreader))
            self.assertEqual("http://127.0.0.1:7897", seen["env"]["https_proxy"])
            self.assertEqual("http://127.0.0.1:7897", seen["env"]["http_proxy"])


if __name__ == "__main__":
    unittest.main()
