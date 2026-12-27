"""The tests of the relay server.

They never call the trade site: a fake answers every request.
"""

from __future__ import annotations

import json
import unittest

from support import (
    FakeAnswer,
    FakeOpener,
    OfflineTestCase,
    RelayServer,
    enable_network_guard,
    raw_request,
    request_for,
)

from relay_service.protocol import decode_body
from relay_service.server import TRADE_HOSTS
from relay_service.upstream import keep_response_headers

enable_network_guard()


class DecodeBodyTest(unittest.TestCase):
    def test_reads_the_body_of_the_request(self) -> None:
        self.assertEqual(decode_body("e30="), b"{}")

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


class RelayTest(OfflineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.trade_site = FakeOpener()

    def relay(self) -> RelayServer:
        """Starts a relay that answers with the fake trade site."""
        return RelayServer(opener=self.trade_site)

    def test_answers_the_health_check(self) -> None:
        with self.relay() as relay:
            status, answer = relay.get()
        self.assertEqual(status, 200)
        self.assertEqual(answer, {"ok": True})

    def test_rejects_a_request_without_the_token(self) -> None:
        with self.relay() as relay:
            status, _ = relay.post(request_for(), token=None)
            self.assertEqual(status, 403)
        self.assertEqual(self.trade_site.requests, [])

    def test_rejects_a_request_with_a_wrong_token(self) -> None:
        with self.relay() as relay:
            status, _ = relay.post(request_for(), token="another-token")  # noqa: S106 - a test value, not a secret
            self.assertEqual(status, 403)
        self.assertEqual(self.trade_site.requests, [])

    def test_rejects_a_request_for_another_host(self) -> None:
        with self.relay() as relay:
            status, _ = relay.post(request_for(host="example.com"))
            self.assertEqual(status, 403)

    def test_rejects_a_request_for_another_path(self) -> None:
        with self.relay() as relay:
            status, _ = relay.post(request_for(path="/api/leagues"))
            self.assertEqual(status, 403)

    def test_rejects_a_request_for_a_path_that_walks_up(self) -> None:
        with self.relay() as relay:
            status, _ = relay.post(request_for(path="/api/trade2/../../admin"))
            self.assertEqual(status, 403)

    def test_rejects_a_request_with_a_method_it_does_not_use(self) -> None:
        with self.relay() as relay:
            status, _ = relay.post(request_for(method="DELETE"))
            self.assertEqual(status, 403)

    def test_rejects_a_request_with_a_body_that_is_not_base64(self) -> None:
        payload = request_for()
        payload["body"] = "not base64!"
        with self.relay() as relay:
            status, _ = relay.post(payload)
            self.assertEqual(status, 400)
        self.assertEqual(self.trade_site.requests, [])

    def test_forwards_the_request_and_answers_with_the_rate_limits(self) -> None:
        with self.relay() as relay:
            status, answer = relay.post(request_for())
        self.assertEqual(status, 200)
        self.assertEqual(answer["status"], 200)
        self.assertEqual(answer["headers"]["X-Rate-Limit-Rules"], "Ip")
        self.assertNotIn("set-cookie", {name.lower() for name in answer["headers"]})
        self.assertEqual(json.loads(answer["body"])["id"], "query-1")

    def test_passes_no_session_data_on(self) -> None:
        with self.relay() as relay:
            relay.post(request_for())
        sent = self.trade_site.requests[0]
        names = {name.lower() for name in sent.headers}
        self.assertNotIn("cookie", names)
        self.assertNotIn("authorization", names)

    def test_sends_the_body_of_the_request_to_the_trade_site(self) -> None:
        with self.relay() as relay:
            relay.post(request_for(body='{"query":{}}'))
        sent = self.trade_site.requests[0]
        self.assertEqual(sent.data, b'{"query":{}}')
        self.assertEqual(sent.get_full_url(), "https://www.pathofexile.com/api/trade2/search/Standard")

    def test_closes_the_answer_of_the_trade_site(self) -> None:
        with self.relay() as relay:
            relay.post(request_for())
        self.assertTrue(self.trade_site.sent[0].closed)

    def test_answers_with_the_rate_limits_of_a_429(self) -> None:
        opener = FakeOpener()
        opener.answers = [
            FakeAnswer(429, {"X-Rate-Limit-Rules": "Ip", "Retry-After": "30"}, b'{"error":"rate limited"}')
        ]
        with RelayServer(opener=opener) as relay:
            status, answer = relay.post(request_for())
        self.assertEqual(status, 429)
        self.assertEqual(answer["status"], 429)
        self.assertEqual(answer["headers"]["X-Rate-Limit-Rules"], "Ip")
        self.assertEqual(answer["headers"]["Retry-After"], "30")

    def test_answers_502_when_the_trade_site_answers_with_a_redirect(self) -> None:
        opener = FakeOpener()
        opener.answers = [FakeAnswer(302, {"Location": "https://example.com/"}, b"")]
        with RelayServer(opener=opener) as relay:
            status, answer = relay.post(request_for())
        self.assertEqual(status, 502)
        self.assertEqual(answer["status"], 502)


class RequestLengthTest(OfflineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.trade_site = FakeOpener()

    def answer_of(self, head: str) -> str:
        """Sends a request with the given head to the relay and reads the answer."""
        with RelayServer(opener=self.trade_site) as relay:
            return raw_request(relay.port, head.encode())

    def test_refuses_a_request_without_a_content_length(self) -> None:
        answer = self.answer_of("POST /relay HTTP/1.1\r\nHost: relay\r\n\r\n")
        self.assertIn("411", answer.split("\r\n")[0])

    def test_refuses_a_request_with_a_length_that_is_not_a_number(self) -> None:
        answer = self.answer_of("POST /relay HTTP/1.1\r\nHost: relay\r\nContent-Length: abc\r\n\r\n")
        self.assertIn("400", answer.split("\r\n")[0])

    def test_refuses_a_request_with_a_negative_length(self) -> None:
        answer = self.answer_of("POST /relay HTTP/1.1\r\nHost: relay\r\nContent-Length: -1\r\n\r\n")
        self.assertIn("400", answer.split("\r\n")[0])

    def test_refuses_a_request_with_a_transfer_encoding(self) -> None:
        answer = self.answer_of(
            "POST /relay HTTP/1.1\r\nHost: relay\r\nTransfer-Encoding: chunked\r\nContent-Length: 2\r\n\r\n"
        )
        self.assertIn("400", answer.split("\r\n")[0])

    def test_refuses_a_request_with_a_body_that_is_too_large(self) -> None:
        answer = self.answer_of("POST /relay HTTP/1.1\r\nHost: relay\r\nContent-Length: 9000000\r\n\r\n")
        self.assertIn("413", answer.split("\r\n")[0])

    def test_refuses_a_method_it_does_not_use(self) -> None:
        answer = self.answer_of("PUT /relay HTTP/1.1\r\nHost: relay\r\nContent-Length: 0\r\n\r\n")
        self.assertIn("405", answer.split("\r\n")[0])


class TradeHostsTest(unittest.TestCase):
    def test_holds_the_hosts_of_the_trade_site(self) -> None:
        self.assertIn("www.pathofexile.com", TRADE_HOSTS)
        self.assertNotIn("example.com", TRADE_HOSTS)


if __name__ == "__main__":
    unittest.main()
