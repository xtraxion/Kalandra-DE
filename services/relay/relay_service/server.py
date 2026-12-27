"""Forwards the trade requests of Kalandra to the trade site, without the session of the user."""

from __future__ import annotations

import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

from .protocol import (
    MAX_BODY,
    REQUEST_TIMEOUT,
    TRADE_PATH_PREFIX,
    RequestError,
    decode_body,
    is_allowed_method,
    is_base64,
    is_safe_path,
    parse_content_length,
    token_matches,
)
from .upstream import Opener, TradeRequest, forward, keep_response_headers

LOGGER = logging.getLogger("relay")

TRADE_HOSTS = frozenset(
    {
        "www.pathofexile.com",
        "de.pathofexile.com",
        "ru.pathofexile.com",
        "fr.pathofexile.com",
        "es.pathofexile.com",
        "br.pathofexile.com",
        "jp.pathofexile.com",
        "pathofexile.tw",
        "poe.kakaogames.com",
    }
)

DEFAULT_HOST = "127.0.0.1"


class RelayHandler(BaseHTTPRequestHandler):
    """Answers the requests of the app and forwards them to the trade site."""

    protocol_version = "HTTP/1.1"

    token: str = ""
    user_agent: str = "kalandra-main"
    opener: Opener | None = None
    read_timeout: int = REQUEST_TIMEOUT

    def setup(self) -> None:
        """Sets a timeout on the connection, so a slow client cannot hold a thread."""
        super().setup()
        self.connection.settimeout(self.read_timeout)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002, ARG002 - the name of the base class
        """Keeps the access log of the base class out of the log of the service."""
        return

    def _authorized(self) -> bool:
        """Whether the request holds the token of the relay."""
        return token_matches(self.token, self.headers.get("x-relay-token"))

    def _send(self, status: int, payload: dict[str, Any], *, close: bool = True) -> None:
        """Answers with the given status and payload."""
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        if close:
            self.close_connection = True
            self.send_header("connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _read_exactly(self, length: int) -> bytes:
        """Reads the body of the request, and refuses a body that does not arrive whole."""
        try:
            body = self.rfile.read(length)
        except TimeoutError as error:
            raise RequestError(408, "the client sent the body too slowly") from error
        if len(body) != length:
            raise RequestError(400, "the body is shorter than the length it announces")
        return body

    def _drain_body(self) -> None:
        """Reads the body of a request the relay does not answer, so the connection stays usable."""
        try:
            length = parse_content_length(self.headers)
        except RequestError:
            self.close_connection = True
            return
        try:
            self.rfile.read(length)
        except (TimeoutError, OSError):
            self.close_connection = True

    def _reject(self, error: RequestError) -> None:
        """Answers with the status of the refusal and closes the connection."""
        LOGGER.warning("rejected a request: %s", error.reason)
        self._send(error.status, {"error": error.reason}, close=True)

    def _read_raw_body(self) -> bytes | None:
        """Reads the body of the request, and answers with a refusal when it cannot use it."""
        try:
            length = parse_content_length(self.headers)
        except RequestError as error:
            self._reject(error)
            return None
        try:
            return self._read_exactly(length)
        except RequestError as error:
            self._reject(error)
            return None

    def _read_envelope(self) -> dict[str, object] | None:
        """Reads the envelope of the app, and answers with a refusal when it cannot use it."""
        raw_body = self._read_raw_body()
        if raw_body is None:
            return None
        if not self._authorized():
            LOGGER.warning("rejected a request without a valid token")
            self._send(403, {})
            return None
        try:
            parsed: object = json.loads(raw_body.decode())
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send(400, {})
            return None
        if not isinstance(parsed, dict):
            self._send(400, {})
            return None
        return cast("dict[str, object]", parsed)

    def _trade_request(self, envelope: dict[str, object]) -> TradeRequest | None:
        """Reads the trade request of the envelope, and answers with a refusal when it may not go."""
        host = str(envelope.get("host", ""))
        path = str(envelope.get("path", "/"))
        method = str(envelope.get("method", "GET")).upper()
        if host not in TRADE_HOSTS or not is_safe_path(path) or not is_allowed_method(method):
            LOGGER.warning("rejected a request for %s%s", host, path)
            self._send(403, {})
            return None
        raw_body = envelope.get("body")
        if raw_body is not None and not is_base64(raw_body):
            LOGGER.warning("rejected a request with a body that is not base64")
            self._send(400, {})
            return None
        raw_headers = envelope.get("headers")
        names = cast("dict[object, object]", raw_headers) if isinstance(raw_headers, dict) else {}
        return TradeRequest(
            host=host,
            path=path,
            method=method,
            body=decode_body(raw_body),
            headers={name: value for name, value in names.items() if isinstance(name, str) and isinstance(value, str)},
            user_agent=self.user_agent,
        )

    def do_POST(self) -> None:
        """Forwards one trade request to the trade site."""
        if self.path != "/relay":
            self._drain_body()
            self._send(404, {})
            return
        envelope = self._read_envelope()
        if envelope is None:
            return
        request = self._trade_request(envelope)
        if request is None:
            return
        status, response_headers, response_body = forward(request, opener=self.opener)
        LOGGER.info("%s %s%s -> %s", request.method, request.host, request.path, status)
        self._send(
            status,
            {
                "status": status,
                "headers": keep_response_headers(response_headers),
                "body": response_body.decode("utf-8", "replace"),
            },
        )

    def do_GET(self) -> None:
        """Answers the health check of the app."""
        self._drain_body()
        if self.path == "/health":
            self._send(200, {"ok": True})
            return
        self._send(404, {})

    def _method_not_allowed(self) -> None:
        """Answers a method the relay does not use."""
        self._drain_body()
        self.send_response(405)
        self.send_header("allow", "GET, POST")
        self.send_header("connection", "close")
        self.send_header("content-length", "0")
        self.end_headers()
        self.close_connection = True

    do_PUT = _method_not_allowed  # noqa: N815 - the name the base class looks for
    do_PATCH = _method_not_allowed  # noqa: N815 - the name the base class looks for
    do_DELETE = _method_not_allowed  # noqa: N815 - the name the base class looks for
    do_HEAD = _method_not_allowed  # noqa: N815 - the name the base class looks for
    do_OPTIONS = _method_not_allowed  # noqa: N815 - the name the base class looks for


def serve(port: int, token: str, user_agent: str, host: str = DEFAULT_HOST) -> None:
    """Runs the relay until it is stopped."""
    if not token:
        message = "the relay needs a token"
        raise ValueError(message)
    RelayHandler.token = token
    RelayHandler.user_agent = user_agent
    server = ThreadingHTTPServer((host, port), RelayHandler)
    LOGGER.info("relay listening on %s port %s", host, port)
    server.serve_forever()


def main() -> None:
    """Runs the relay with the settings of the environment."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    port = int(os.environ.get("RELAY_PORT", "8788"))
    token = os.environ.get("RELAY_TOKEN", "")
    user_agent = os.environ.get("RELAY_USER_AGENT", "kalandra-main (https://github.com/xtraxion/Kalandra-DE)")
    host = os.environ.get("RELAY_HOST", DEFAULT_HOST)
    if not token:
        LOGGER.error("no token is set, so the relay stops")
        raise SystemExit(1)
    serve(port, token, user_agent, host)


__all__ = [
    "DEFAULT_HOST",
    "MAX_BODY",
    "TRADE_HOSTS",
    "TRADE_PATH_PREFIX",
    "RelayHandler",
    "main",
    "serve",
]
