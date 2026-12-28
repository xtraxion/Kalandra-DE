"""Every answer ends its connection, including rejected requests."""

import http.client
import json
import unittest

from support import TOKEN, OfflineTestCase, RelayServer, request_for


class ConnectionTest(OfflineTestCase):
    def test_answers_close_the_connection(self) -> None:
        cases: list[tuple[str, str, str | None, dict[str, str], int]] = [
            ("GET", "/health", None, {}, 200),
            ("POST", "/relay", json.dumps(request_for()), {"x-relay-token": TOKEN}, 200),
            ("POST", "/relay", "{}", {}, 403),
            ("POST", "/missing", "ignored", {}, 404),
            ("PUT", "/relay", "", {}, 405),
        ]
        with RelayServer() as relay:
            for method, path, body, headers, expected in cases:
                with self.subTest(method=method, path=path, expected=expected):
                    connection = http.client.HTTPConnection("127.0.0.1", relay.port, timeout=5)
                    try:
                        connection.request(method, path, body=body, headers=headers)
                        response = connection.getresponse()
                        self.assertEqual(response.status, expected)
                        self.assertEqual(response.getheader("connection"), "close")
                        self.assertTrue(response.will_close)
                        response.read()
                        self.assertIsNone(connection.sock)
                    finally:
                        connection.close()


if __name__ == "__main__":
    unittest.main()
