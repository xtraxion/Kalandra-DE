"""The fakes and the helpers of the relay tests.

Nothing here calls the trade site: a fake answers every request, and a guard
refuses every name and address that leaves the machine.
"""

from __future__ import annotations

import base64
import http.client
import json
import socket
import threading
import unittest
from email.message import Message
from typing import TYPE_CHECKING, Any, Self, cast

if TYPE_CHECKING:
    import urllib.request

from relay_service.server import RelayHandler

TOKEN = "a-token-1234"  # noqa: S105 - a test value, not a secret

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


class NetworkGuard:
    """Refuses every name and address that leaves the machine, so no test calls a live site."""

    def __init__(self) -> None:
        self.blocked: list[object] = []
        self.started = False
        self._connect = socket.socket.connect
        self._create = socket.create_connection
        self._getaddrinfo = socket.getaddrinfo

    def __enter__(self) -> Self:
        """Starts to watch every connection."""
        if self.started:
            return self
        self.started = True
        guard = self

        def connect(sock: socket.socket, address: object) -> object:
            """Refuses an address that is not on this machine."""
            if not guard._is_local(address):
                guard.blocked.append(address)
                message = f"the tests must not connect to {address}"
                raise OSError(message)
            return guard._connect(sock, cast("Any", address))

        def create_connection(address: object, *args: object, **kwargs: object) -> socket.socket:
            """Refuses an address that is not on this machine."""
            if not guard._is_local(address):
                guard.blocked.append(address)
                message = f"the tests must not connect to {address}"
                raise OSError(message)
            return guard._create(cast("Any", address), *cast("Any", args), **cast("Any", kwargs))

        def getaddrinfo(host: object, port: object, *args: object, **kwargs: object) -> list[Any]:
            """Refuses a name that is not on this machine."""
            if not guard._is_local(host):
                guard.blocked.append(host)
                message = f"the tests must not look up {host}"
                raise OSError(message)
            found = guard._getaddrinfo(cast("Any", host), cast("Any", port), *cast("Any", args), **cast("Any", kwargs))
            return cast("list[Any]", found)

        socket.socket.connect = connect  # type: ignore[method-assign]
        socket.create_connection = create_connection  # type: ignore[assignment]
        socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]
        return self

    def __exit__(self, *args: object) -> None:
        """Stops watching the connections."""
        if not self.started:
            return
        self.started = False
        socket.socket.connect = self._connect  # type: ignore[method-assign]
        socket.create_connection = self._create  # type: ignore[assignment]
        socket.getaddrinfo = self._getaddrinfo  # type: ignore[assignment]

    @staticmethod
    def _is_local(address: object) -> bool:
        """Whether the address is on this machine."""
        if isinstance(address, tuple) and address:
            return str(cast("object", address[0])) in LOOPBACK
        if isinstance(address, (str, bytes)):
            return str(address) in LOOPBACK
        return True


GUARD = NetworkGuard()


def enable_network_guard() -> None:
    """Refuses every connection that leaves the machine, for the whole test module."""
    GUARD.__enter__()


class FakeAnswer:
    """The answer of the fake trade site."""

    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status = status
        self.headers = Message()
        for name, value in headers.items():
            self.headers[name] = value
        self._body = body
        self.closed = False

    def read(self, amount: int = -1) -> bytes:
        """Reads the body of the answer."""
        if amount < 0:
            return self._body
        return self._body[:amount]

    def close(self) -> None:
        """Records that the relay closed the answer."""
        self.closed = True


def default_answer() -> FakeAnswer:
    """The answer the fake trade site gives when it has no other one."""
    return FakeAnswer(
        200,
        {
            "X-Rate-Limit-Rules": "Ip",
            "Set-Cookie": "POESESSID=secret",
            "Content-Type": "application/json",
        },
        json.dumps({"id": "query-1", "result": []}).encode(),
    )


class FakeOpener:
    """Stands in for the trade site and records what it received."""

    def __init__(self, answers: list[Any] | None = None) -> None:
        self.requests: list[urllib.request.Request] = []
        self.answers = list(answers) if answers else []
        self.sent: list[Any] = []

    def open(self, request: urllib.request.Request, timeout: float = 0) -> Any:  # noqa: ANN401, ARG002 - a fake answers many kinds
        """Answers one request of the relay."""
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else default_answer()
        self.sent.append(answer)
        return answer


class RelayServer:
    """Runs the relay on a port of its own."""

    def __init__(self, token: str = TOKEN, opener: FakeOpener | None = None) -> None:
        RelayHandler.token = token
        RelayHandler.user_agent = "kalandra-test"
        RelayHandler.opener = opener if opener is not None else FakeOpener()
        self.server = __import__("http.server", fromlist=["ThreadingHTTPServer"]).ThreadingHTTPServer(
            ("127.0.0.1", 0), RelayHandler
        )
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        """Starts the relay."""
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        """Stops the relay."""
        self.server.shutdown()
        self.server.server_close()

    def post(
        self,
        payload: dict[str, Any],
        token: str | None = TOKEN,
        headers: dict[str, str] | None = None,
        raw: bytes | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Sends one envelope to the relay and reads the answer."""
        body = raw if raw is not None else json.dumps(payload).encode()
        request_headers = {"content-type": "application/json"}
        if token:
            request_headers["x-relay-token"] = token
        request_headers.update(headers or {})
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("POST", "/relay", body=body, headers=request_headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode())
        finally:
            connection.close()

    def get(self, path: str = "/health") -> tuple[int, dict[str, Any]]:
        """Sends a request to the relay and reads the answer."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode())
        finally:
            connection.close()


def raw_request(port: int, request: bytes, wait: float = 5) -> str:
    """Sends bytes to the relay and reads the answer as text."""
    with socket.create_connection(("127.0.0.1", port), timeout=wait) as connection:
        connection.sendall(request)
        connection.shutdown(socket.SHUT_WR)
        parts: list[bytes] = []
        while True:
            part = connection.recv(4096)
            if not part:
                break
            parts.append(part)
    return b"".join(parts).decode("utf-8", "replace")


def request_for(
    host: str = "www.pathofexile.com",
    path: str = "/api/trade2/search/Standard",
    body: str = "{}",
    method: str = "POST",
) -> dict[str, Any]:
    """Builds the envelope of a trade request."""
    return {
        "host": host,
        "path": path,
        "method": method,
        "headers": {
            "accept": "application/json",
            "content-type": "application/json",
            "cookie": "POESESSID=GEHEIMTEST",
            "authorization": "Bearer GEHEIMTEST",
        },
        "body": base64.b64encode(body.encode()).decode(),
    }


class OfflineTestCase(unittest.TestCase):
    """A test case that fails when the code under it opens a connection to the internet."""

    def setUp(self) -> None:
        """Starts the guard against connections that leave the machine."""
        enable_network_guard()
        self.guard = GUARD
