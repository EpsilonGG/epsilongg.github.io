import io
import os
import unittest
import urllib.error
import urllib.request
from unittest import mock

from scripts import trigger_fetch


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeOpener:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = 0

    def open(self, req, timeout=None):
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class ProxyRouteTests(unittest.TestCase):
    def test_daily_proxy_is_first_route(self):
        with mock.patch.dict(os.environ, {"DAILY_PROXY": "http://127.0.0.1:7897"}):
            routes = trigger_fetch.api_routes()
        self.assertEqual("DAILY_PROXY", routes[0][0])
        self.assertEqual("直连", routes[1][0])
        handler = next(h for h in routes[0][1].handlers if isinstance(h, urllib.request.ProxyHandler))
        self.assertEqual("http://127.0.0.1:7897", handler.proxies["https"])

    def test_without_daily_proxy_env_route_comes_first(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            routes = trigger_fetch.api_routes()
        self.assertEqual("环境代理", routes[0][0])
        self.assertEqual("直连", routes[1][0])

    def test_transport_failure_falls_back_to_next_route(self):
        bad = FakeOpener(urllib.error.URLError("CONNECT tunnel failed 502"))
        good = FakeOpener(FakeResponse(b'{"ok":true}'))
        with mock.patch.object(trigger_fetch, "api_routes", return_value=[("bad", bad), ("good", good)]):
            status, body = trigger_fetch._api("GET", "/user", "")
        self.assertEqual(200, status)
        self.assertEqual({"ok": True}, body)
        self.assertEqual(1, bad.calls)
        self.assertEqual(1, good.calls)

    def test_http_error_is_business_response_not_retried(self):
        err = urllib.error.HTTPError("https://api.github.com", 403, "forbidden", {}, io.BytesIO(b'{"message":"no"}'))
        first = FakeOpener(err)
        second = FakeOpener(FakeResponse(b'{"ok":true}'))
        with mock.patch.object(trigger_fetch, "api_routes", return_value=[("first", first), ("second", second)]):
            status, body = trigger_fetch._api("GET", "/user", "")
        self.assertEqual(403, status)
        self.assertEqual({"message": "no"}, body)
        self.assertEqual(1, first.calls)
        self.assertEqual(0, second.calls)


if __name__ == "__main__":
    unittest.main()
