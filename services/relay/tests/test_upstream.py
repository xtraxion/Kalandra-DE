"""The tests of the part of the relay that talks to the trade site."""

from __future__ import annotations

import io
import threading
import unittest
import urllib.error
import urllib.request
from email.message import Message
from http.server import BaseHTTPRequestHandler, HTTPServer

from support import FakeAnswer, FakeOpener, OfflineTestCase, enable_network_guard

from relay_service.upstream import (
    MAX_UPSTREAM_BODY,
    NoRedirectHandler,
    TradeRequest,
    build_opener,
    forward,
)

enable_network_guard()


def request_for(path: str = "/api/trade2/search/Standard") -> TradeRequest:
    """Builds the request the relay sends to the trade site."""
    return TradeRequest(
        host="www.pathofexile.com",
        path=path,
        method="POST",
        body=b"{}",
        headers={"accept": "application/json", "content-type": "application/json"},
    )


class BrokenOpener:
    """An opener that fails like a network failure."""

    def open(self, request: urllib.request.Request, timeout: float = 0) -> FakeAnswer:  # noqa: ARG002 - the name of the caller
        """Fails like a network failure."""
        message = "no route to host"
        raise OSError(message)


class ForwardTest(OfflineTestCase):
    def test_sends_the_request_to_the_trade_site(self) -> None:
        opener = FakeOpener()
        status, headers, _ = forward(request_for(), opener=opener)
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Rate-Limit-Rules"], "Ip")
        self.assertEqual(opener.requests[0].get_full_url(), "https://www.pathofexile.com/api/trade2/search/Standard")

    def test_passes_no_cookie_and_no_token_on(self) -> None:
        opener = FakeOpener()
        request = TradeRequest(
            host="www.pathofexile.com",
            path="/api/trade2/search/Standard",
            method="POST",
            body=b"{}",
            headers={"cookie": "POESESSID=secret", "authorization": "Bearer secret", "accept": "application/json"},
        )
        forward(request, opener=opener)
        names = {name.lower() for name in opener.requests[0].headers}
        self.assertNotIn("cookie", names)
        self.assertNotIn("authorization", names)
        self.assertIn("accept", names)

    def test_closes_the_answer(self) -> None:
        opener = FakeOpener()
        forward(request_for(), opener=opener)
        self.assertTrue(opener.sent[0].closed)

    def test_answers_502_when_the_trade_site_is_gone(self) -> None:
        status, _, body = forward(request_for(), opener=BrokenOpener())
        self.assertEqual(status, 502)
        self.assertIn(b"upstream failure", body)

    def test_answers_502_when_the_answer_is_too_large(self) -> None:
        opener = FakeOpener()
        opener.answers = [FakeAnswer(200, {}, b"x" * (MAX_UPSTREAM_BODY + 1))]
        status, _, body = forward(request_for(), opener=opener)
        self.assertEqual(status, 502)
        self.assertIn(b"upstream failure", body)

    def test_refuses_a_redirect(self) -> None:
        opener = FakeOpener()
        opener.answers = [FakeAnswer(302, {"Location": "https://example.com/"}, b"")]
        status, _, body = forward(request_for(), opener=opener)
        self.assertEqual(status, 502)
        self.assertIn(b"upstream redirect", body)

    def test_keeps_the_status_and_the_headers_of_a_429(self) -> None:
        opener = FakeOpener()
        opener.answers = [FakeAnswer(429, {"X-Rate-Limit-Rules": "Ip", "Retry-After": "30"}, b"{}")]
        status, headers, _ = forward(request_for(), opener=opener)
        self.assertEqual(status, 429)
        self.assertEqual(headers["Retry-After"], "30")

    def test_keeps_the_status_of_an_error_of_the_trade_site(self) -> None:
        error = urllib.error.HTTPError(
            "https://www.pathofexile.com/api/trade2/search/Standard",
            404,
            "Not Found",
            Message(),
            None,
        )
        opener = FakeOpener()
        opener.answers = [error]
        status, _, _ = forward(request_for(), opener=opener)
        self.assertEqual(status, 404)


class NoRedirectHandlerTest(unittest.TestCase):
    def test_refuses_to_build_a_new_request(self) -> None:
        handler = NoRedirectHandler()
        request = urllib.request.Request("https://www.pathofexile.com/api/trade2/search/Standard")
        stream = io.BytesIO(b"")
        self.assertIsNone(handler.redirect_request(request, stream, 302, "Found", Message(), "https://example.com/"))

    def test_the_opener_does_not_follow_a_redirect(self) -> None:
        seen: list[str] = []

        class RedirectingSite(BaseHTTPRequestHandler):
            """A site that sends every request to another path."""

            def do_GET(self) -> None:
                """Answers with a redirect to another path."""
                seen.append(self.path)
                self.send_response(302)
                self.send_header("location", "/second")
                self.send_header("content-length", "0")
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002, ARG002 - the base class
                """Keeps the log of the base class out of the log of the test."""
                return

        server = HTTPServer(("127.0.0.1", 0), RedirectingSite)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            opener = build_opener()
            url = f"http://127.0.0.1:{server.server_port}/first"
            with self.assertRaises(urllib.error.HTTPError):
                opener.open(urllib.request.Request(url), timeout=5)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(seen, ["/first"])


if __name__ == "__main__":
    unittest.main()
