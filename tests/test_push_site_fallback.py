import unittest
from unittest import mock

from scripts import push_site


class PushFallbackTests(unittest.TestCase):
    def test_transport_markers(self):
        self.assertTrue(push_site.is_transport_error("fatal: CONNECT tunnel failed, response 502"))
        self.assertTrue(push_site.is_transport_error("schannel: failed to receive handshake"))
        self.assertTrue(push_site.is_transport_error("Recv failure: Connection was reset"))
        self.assertFalse(push_site.is_transport_error("error: failed to push some refs"))
        self.assertFalse(push_site.is_transport_error("Permission denied to EpsilonGG"))

    def test_attempts_proxy_then_direct(self):
        self.assertEqual(["http://127.0.0.1:7897", None],
                         push_site.push_attempts("http://127.0.0.1:7897"))
        self.assertEqual([None], push_site.push_attempts(None))

    def test_transport_failure_retries_direct(self):
        calls = []

        def fake(proxy):
            calls.append(proxy)
            if proxy is not None:
                raise push_site.PushTransportError("CONNECT tunnel failed 502")

        with mock.patch.object(push_site, "_push_once", side_effect=fake):
            push_site.push("http://127.0.0.1:7897")
        self.assertEqual(["http://127.0.0.1:7897", None], calls)

    def test_auth_or_git_error_is_not_retried(self):
        calls = []

        def fake(proxy):
            calls.append(proxy)
            raise SystemExit("推送失败")

        with mock.patch.object(push_site, "_push_once", side_effect=fake):
            with self.assertRaises(SystemExit):
                push_site.push("http://127.0.0.1:7897")
        self.assertEqual(["http://127.0.0.1:7897"], calls)

    def test_both_routes_fail_reports_last_error(self):
        def fake(proxy):
            raise push_site.PushTransportError("timeout via " + str(proxy))

        with mock.patch.object(push_site, "_push_once", side_effect=fake):
            with self.assertRaises(SystemExit) as ctx:
                push_site.push("http://127.0.0.1:7897")
        self.assertIn("timeout via None", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
