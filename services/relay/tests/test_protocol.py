"""The tests of the checks that the relay runs on an incoming request."""

from __future__ import annotations

import socket
import unittest
from email.message import Message

from support import OfflineTestCase, enable_network_guard

from relay_service.protocol import (
    MAX_BODY,
    RequestError,
    decode_body,
    is_allowed_method,
    is_base64,
    is_safe_path,
    parse_content_length,
    token_matches,
)

enable_network_guard()


def headers_of(**values: str) -> Message:
    """Builds the headers of a request."""
    message = Message()
    for name, value in values.items():
        message[name.replace("_", "-")] = value
    return message


class ParseContentLengthTest(unittest.TestCase):
    def test_reads_the_length_of_the_body(self) -> None:
        self.assertEqual(parse_content_length(headers_of(content_length="12")), 12)

    def test_refuses_a_request_without_a_length(self) -> None:
        with self.assertRaises(RequestError) as caught:
            parse_content_length(headers_of())
        self.assertEqual(caught.exception.status, 411)

    def test_refuses_a_length_that_is_not_a_number(self) -> None:
        with self.assertRaises(RequestError) as caught:
            parse_content_length(headers_of(content_length="abc"))
        self.assertEqual(caught.exception.status, 400)

    def test_refuses_a_negative_length(self) -> None:
        with self.assertRaises(RequestError) as caught:
            parse_content_length(headers_of(content_length="-1"))
        self.assertEqual(caught.exception.status, 400)

    def test_refuses_a_length_that_is_given_twice(self) -> None:
        message = headers_of(content_length="12")
        message["Content-Length"] = "12"
        with self.assertRaises(RequestError) as caught:
            parse_content_length(message)
        self.assertEqual(caught.exception.status, 400)

    def test_refuses_a_body_with_a_transfer_encoding(self) -> None:
        with self.assertRaises(RequestError) as caught:
            parse_content_length(headers_of(transfer_encoding="chunked", content_length="12"))
        self.assertEqual(caught.exception.status, 400)

    def test_refuses_a_body_that_is_too_large(self) -> None:
        with self.assertRaises(RequestError) as caught:
            parse_content_length(headers_of(content_length=str(MAX_BODY + 1)))
        self.assertEqual(caught.exception.status, 413)


class IsSafePathTest(unittest.TestCase):
    def test_accepts_a_trade_path(self) -> None:
        self.assertTrue(is_safe_path("/api/trade2/search/Standard"))

    def test_refuses_a_path_outside_the_trade_paths(self) -> None:
        self.assertFalse(is_safe_path("/api/leagues"))
        self.assertFalse(is_safe_path("/"))

    def test_refuses_a_path_that_walks_up(self) -> None:
        self.assertFalse(is_safe_path("/api/trade2/../../admin"))
        self.assertFalse(is_safe_path("/api/trade2/search/..%2f..%2fadmin"))
        self.assertFalse(is_safe_path("/api/trade2/./search"))

    def test_refuses_a_path_with_a_control_character(self) -> None:
        self.assertFalse(is_safe_path("/api/trade2/search\nX"))


class IsAllowedMethodTest(unittest.TestCase):
    def test_accepts_get_and_post(self) -> None:
        self.assertTrue(is_allowed_method("GET"))
        self.assertTrue(is_allowed_method("post"))

    def test_refuses_every_other_method(self) -> None:
        self.assertFalse(is_allowed_method("PUT"))
        self.assertFalse(is_allowed_method("DELETE"))
        self.assertFalse(is_allowed_method("TRACE"))


class DecodeBodyTest(unittest.TestCase):
    def test_reads_the_body_of_the_request(self) -> None:
        self.assertEqual(decode_body("e30="), b"{}")

    def test_ignores_a_body_that_is_not_base64(self) -> None:
        self.assertEqual(decode_body("not base64!"), b"")
        self.assertEqual(decode_body(None), b"")

    def test_tells_a_body_that_is_not_base64(self) -> None:
        self.assertFalse(is_base64("not base64!"))
        self.assertFalse(is_base64(42))
        self.assertTrue(is_base64("e30="))


class TokenMatchesTest(unittest.TestCase):
    def test_accepts_the_token_of_the_relay(self) -> None:
        self.assertTrue(token_matches("a-token", "a-token"))

    def test_refuses_another_token(self) -> None:
        self.assertFalse(token_matches("a-token", "b-token"))
        self.assertFalse(token_matches("a-token", "a-toke"))
        self.assertFalse(token_matches("a-token", None))

    def test_refuses_every_token_when_the_relay_has_none(self) -> None:
        self.assertFalse(token_matches("", "a-token"))


class OfflineGuardTest(OfflineTestCase):
    def test_refuses_a_connection_that_leaves_the_machine(self) -> None:
        with self.assertRaises(OSError):
            socket.create_connection(("example.com", 80))
        self.assertIn(("example.com", 80), self.guard.blocked)

    def test_refuses_a_name_that_leaves_the_machine(self) -> None:
        with self.assertRaises(OSError):
            socket.getaddrinfo("example.com", 80)
        self.assertIn("example.com", self.guard.blocked)


if __name__ == "__main__":
    unittest.main()
