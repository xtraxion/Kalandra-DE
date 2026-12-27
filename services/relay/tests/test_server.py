"""The tests of the relay service.

They never call the trade site: a fake answers every request.
"""

from __future__ import annotations

import base64
import http.client
import json
import threading
import unittest
from typing import TYPE_CHECKING, Any, Self
from unittest.mock import patch

if TYPE_CHECKING:
    import urllib.request

from relay_service.server import (
    TRADE_HOSTS,
    RelayHandler,
    decode_body,
    keep_response_headers,
)

TOKEN = "a-token-1234"  # noqa: S105 - a test value, not a secret


class FakeAnswer:
    """The answer of the fake trade site."""

    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status = status
        self.headers = headers
        self._body = body

    def info(self) -> dict[str, str]:
        return self.headers

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return


class FakeTradeSite:
    """Stands in for the trade site and records what it received."""

    def __init__(self) -> None:
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: int = 0) -> FakeAnswer:  # noqa: ARG002 - the name of the function that calls this
        self.requests.append(request)
        body = json.dumps({"id": "query-1", "result": []}).encode()
        return FakeAnswer(
            200,
            {
                "X-Rate-Limit-Rules": "Ip",
                "Set-Cookie": "POESESSID=secret",
                "Content-Type": "application/json",
            },
            body,
        )


class RelayServer:
    """Runs the relay on a port of its own."""

    def __init__(self, token: str = TOKEN) -> None:
        RelayHandler.token = token
        RelayHandler.user_agent = "kalandra-test"
        self.server = __import__("http.server", fromlist=["ThreadingHTTPServer"]).ThreadingHTTPServer(
            ("127.0.0.1", 0), RelayHandler
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def post(self, payload: dict[str, Any], token: str | None = TOKEN) -> tuple[int, dict[str, Any]]:
        body = json.dumps(payload).encode()
        headers = {"content-type": "application/json"}
        if token:
            headers["x-relay-token"] = token
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("POST", "/relay", body=body, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode())
        finally:
            connection.close()


def request_for(
    host: str = "www.pathofexile.com",
    path: str = "/api/trade2/search/Standard",
    body: str = "{}",
) -> dict[str, Any]:
    return {
        "host": host,
        "path": path,
        "method": "POST",
        "headers": {
            "accept": "application/json",
            "content-type": "application/json",
            "cookie": "POESESSID=GEHEIMTEST",
            "authorization": "Bearer GEHEIMTEST",
        },
        "body": base64.b64encode(body.encode()).decode(),
    }


class DecodeBodyTest(unittest.TestCase):
    def test_reads_the_body_of_the_request(self) -> None:
        self.assertEqual(decode_body(base64.b64encode(b"{}").decode()), b"{}")

    def test_ignores_a_body_that_is_not_base64(self) -> None:
        self.assertEqual(decode_body("not base64!"), b"")
        self.assertEqual(decode_body(None), b"")


class KeepResponseHeadersTest(unittest.TestCase):
    def test_keeps_the_rate_limit_headers(self) -> None:
        headers = keep_response_headers(
            {
                "X-Rate-Limit-Rules": "Ip",
                "Retry-After": "30",
                "Set-Cookie": "POESESSID=secret",
                "Content-Type": "application/json",
            }
        )
        self.assertEqual(headers, {"X-Rate-Limit-Rules": "Ip", "Retry-After": "30"})


class RelayTest(unittest.TestCase):
    def setUp(self) -> None:
        self.trade_site = FakeTradeSite()
        self.patcher = patch("relay_service.server.urllib.request.urlopen", self.trade_site)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_answers_the_health_check(self) -> None:
        with RelayServer() as relay:
            connection = http.client.HTTPConnection("127.0.0.1", relay.port, timeout=10)
            try:
                connection.request("GET", "/health")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read().decode()), {"ok": True})
            finally:
                connection.close()

    def test_rejects_a_request_without_the_token(self) -> None:
        with RelayServer() as relay:
            status, _ = relay.post(request_for(), token=None)
            self.assertEqual(status, 403)
        self.assertEqual(self.trade_site.requests, [])

    def test_rejects_a_request_for_another_host(self) -> None:
        with RelayServer() as relay:
            status, _ = relay.post(request_for(host="example.com"))
            self.assertEqual(status, 403)

    def test_rejects_a_request_for_another_path(self) -> None:
        with RelayServer() as relay:
            status, _ = relay.post(request_for(path="/api/leagues"))
            self.assertEqual(status, 403)

    def test_forwards_the_request_and_answers_with_the_rate_limits(self) -> None:
        with RelayServer() as relay:
            status, answer = relay.post(request_for())
        self.assertEqual(status, 200)
        self.assertEqual(answer["status"], 200)
        self.assertEqual(answer["headers"]["X-Rate-Limit-Rules"], "Ip")
        self.assertNotIn("set-cookie", {name.lower() for name in answer["headers"]})
        self.assertEqual(json.loads(answer["body"])["id"], "query-1")

    def test_passes_no_session_data_on(self) -> None:
        with RelayServer() as relay:
            relay.post(request_for())
        sent = self.trade_site.requests[0]
        names = {name.lower() for name in sent.headers}
        self.assertNotIn("cookie", names)
        self.assertNotIn("authorization", names)

    def test_sends_the_body_of_the_request_to_the_trade_site(self) -> None:
        with RelayServer() as relay:
            relay.post(request_for(body='{"query":{}}'))
        sent = self.trade_site.requests[0]
        self.assertEqual(sent.data, b'{"query":{}}')
        self.assertEqual(sent.get_full_url(), "https://www.pathofexile.com/api/trade2/search/Standard")


class TradeHostsTest(unittest.TestCase):
    def test_holds_the_hosts_of_the_trade_site(self) -> None:
        self.assertIn("www.pathofexile.com", TRADE_HOSTS)
        self.assertNotIn("example.com", TRADE_HOSTS)


if __name__ == "__main__":
    unittest.main()
