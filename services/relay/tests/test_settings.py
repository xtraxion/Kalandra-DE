"""The tests of the settings and the connection handling of the relay."""

from __future__ import annotations

import http.client
import json
import os
import socket
import unittest
from unittest.mock import patch

from support import FakeOpener, OfflineTestCase, RelayServer, enable_network_guard, raw_request, request_for

from relay_service import server as server_module
from relay_service.server import DEFAULT_HOST, RelayHandler, serve

enable_network_guard()


class ServeTest(unittest.TestCase):
    def test_refuses_to_run_without_a_token(self) -> None:
        with self.assertRaises(ValueError):
            serve(0, "", "kalandra-test")

    def test_binds_to_the_loopback_address_by_default(self) -> None:
        self.assertEqual(DEFAULT_HOST, "127.0.0.1")


class MainTest(unittest.TestCase):
    def test_stops_when_no_token_is_set(self) -> None:
        with patch.dict(os.environ, {"RELAY_TOKEN": ""}), self.assertRaises(SystemExit):
            server_module.main()

    def test_uses_the_host_of_the_environment(self) -> None:
        calls: list[tuple[int, str, str, str]] = []

        def fake_serve(port: int, token: str, user_agent: str, host: str = DEFAULT_HOST) -> None:
            """Records the settings the relay would run with."""
            calls.append((port, token, user_agent, host))

        with (
            patch.dict(os.environ, {"RELAY_TOKEN": "a-token", "RELAY_HOST": "192.168.111.24"}),
            patch.object(server_module, "serve", fake_serve),
        ):
            server_module.main()
        self.assertEqual(calls[0][3], "192.168.111.24")

    def test_binds_to_the_loopback_address_without_an_environment_host(self) -> None:
        calls: list[tuple[int, str, str, str]] = []

        def fake_serve(port: int, token: str, user_agent: str, host: str = DEFAULT_HOST) -> None:
            """Records the settings the relay would run with."""
            calls.append((port, token, user_agent, host))

        environment = {name: value for name, value in os.environ.items() if name != "RELAY_HOST"}
        with (
            patch.dict(os.environ, environment, clear=True),
            patch.dict(os.environ, {"RELAY_TOKEN": "a-token"}),
            patch.object(server_module, "serve", fake_serve),
        ):
            server_module.main()
        self.assertEqual(calls[0][3], "127.0.0.1")


class ConnectionTest(OfflineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.trade_site = FakeOpener()

    def test_answers_a_second_request_on_the_same_connection(self) -> None:
        with RelayServer(opener=self.trade_site) as relay:
            connection = http.client.HTTPConnection("127.0.0.1", relay.port, timeout=10)
            try:
                body = json.dumps(request_for()).encode()
                connection.request("POST", "/relay", body=body, headers={"x-relay-token": "wrong-token"})
                first = connection.getresponse()
                first_status = first.status
                first.read()
                connection.request("GET", "/health")
                second = connection.getresponse()
                second_status = second.status
                second.read()
            finally:
                connection.close()
        self.assertEqual(first_status, 403)
        self.assertEqual(second_status, 200)

    def test_closes_the_connection_after_a_refused_length(self) -> None:
        with RelayServer(opener=self.trade_site) as relay:
            answer = raw_request(relay.port, b"POST /relay HTTP/1.1\r\nHost: relay\r\nContent-Length: x\r\n\r\n")
        self.assertIn("400", answer.split("\r\n")[0])
        self.assertIn("close", answer.lower())

    def test_closes_the_connection_when_the_body_comes_too_slowly(self) -> None:
        previous = RelayHandler.read_timeout
        RelayHandler.read_timeout = 1
        try:
            with (
                RelayServer(opener=self.trade_site) as relay,
                socket.create_connection(("127.0.0.1", relay.port), timeout=10) as connection,
            ):
                connection.sendall(b"POST /relay HTTP/1.1\r\nHost: relay\r\nContent-Length: 100\r\n\r\nshort")
                connection.settimeout(10)
                answer = connection.recv(4096).decode("utf-8", "replace")
        finally:
            RelayHandler.read_timeout = previous
        self.assertIn("408", answer.split("\r\n")[0])


if __name__ == "__main__":
    unittest.main()
