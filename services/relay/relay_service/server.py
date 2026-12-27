"""Forwards the trade requests of Kalandra to the trade site, without the session of the user."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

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

TRADE_PATH_PREFIX = "/api/trade2/"

# The relay passes these headers on to the trade site.
ALLOWED_REQUEST_HEADERS = frozenset({"accept", "content-type"})

# The relay answers with these headers, so the app can read the rate limits.
ALLOWED_RESPONSE_HEADERS = "x-rate-limit"

MAX_BODY = 2 * 1024 * 1024


@dataclass
class TradeRequest:
    """One request of the app, with the headers it wants to pass on."""

    host: str
    path: str
    method: str
    body: bytes
    headers: dict[str, str] = field(default_factory=lambda: cast("dict[str, str]", {}))
    user_agent: str = "kalandra-main"


def decode_body(value: object) -> bytes:
    """Reads the body of the request, which the app sends base64 encoded."""
    if not isinstance(value, str):
        return b""
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return b""


def keep_response_headers(headers: dict[str, str]) -> dict[str, str]:
    """Keeps the rate limit headers of the answer, and nothing else."""
    return {
        name: value
        for name, value in headers.items()
        if name.lower().startswith(ALLOWED_RESPONSE_HEADERS) or name.lower() == "retry-after"
    }


def forward(request: TradeRequest) -> tuple[int, dict[str, str], bytes]:
    """Sends one request to the trade site and returns its answer."""
    outgoing = urllib.request.Request(
        url=f"https://{request.host}{request.path}",
        data=request.body or None,
        method=request.method,
    )
    for name, value in request.headers.items():
        if name.lower() in ALLOWED_REQUEST_HEADERS:
            outgoing.add_header(name, value)
    outgoing.add_header("User-Agent", request.user_agent)
    try:
        # The host comes from the list above, so the scheme is always https
        with urllib.request.urlopen(outgoing, timeout=30) as response:  # noqa: S310
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()
    except Exception as error:  # noqa: BLE001 - a network failure must not stop the relay
        LOGGER.warning("error forwarding %s%s: %s", request.host, request.path, error)
        return 502, {}, b'{"error":"upstream failure"}'


class RelayHandler(BaseHTTPRequestHandler):
    """Answers the requests of the app and forwards them to the trade site."""

    protocol_version = "HTTP/1.1"

    token: str = ""
    user_agent: str = "kalandra-main"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002, ARG002 - the name of the base class
        """Keeps the access log of the base class out of the log of the service."""
        return

    def _authorized(self) -> bool:
        """Whether the request holds the token of the relay."""
        if not self.token:
            return True
        return self.headers.get("x-relay-token") == self.token

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        """Answers with the given status and payload."""
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        """Forwards one trade request to the trade site."""
        if self.path != "/relay":
            self._send(404, {})
            return
        if not self._authorized():
            LOGGER.warning("rejected a request without a valid token")
            self._send(403, {})
            return
        length = int(self.headers.get("content-length") or 0)
        if length > MAX_BODY:
            self._send(413, {})
            return
        try:
            parsed: object = json.loads(self.rfile.read(length).decode())
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send(400, {})
            return
        if not isinstance(parsed, dict):
            self._send(400, {})
            return
        request = cast("dict[str, object]", parsed)
        host = str(request.get("host", ""))
        path = str(request.get("path", "/"))
        method = str(request.get("method", "GET")).upper()
        if host not in TRADE_HOSTS or not path.startswith(TRADE_PATH_PREFIX):
            LOGGER.warning("rejected a request for %s%s", host, path)
            self._send(403, {})
            return
        raw = request.get("headers")
        raw_headers: dict[object, object] = cast("dict[object, object]", raw) if isinstance(raw, dict) else {}
        headers = {
            name: value for name, value in raw_headers.items() if isinstance(name, str) and isinstance(value, str)
        }
        status, response_headers, response_body = forward(
            TradeRequest(
                host=host,
                path=path,
                method=method,
                body=decode_body(request.get("body")),
                headers=headers,
                user_agent=self.user_agent,
            )
        )
        LOGGER.info("%s %s%s -> %s", method, host, path, status)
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
        if self.path == "/health":
            self._send(200, {"ok": True})
            return
        self._send(404, {})


def serve(port: int, token: str, user_agent: str, host: str = "0.0.0.0") -> None:  # noqa: S104 - the relay serves the local network
    """Runs the relay until it is stopped."""
    RelayHandler.token = token
    RelayHandler.user_agent = user_agent
    server = ThreadingHTTPServer((host, port), RelayHandler)
    LOGGER.info("relay listening on port %s", port)
    server.serve_forever()


def main() -> None:
    """Runs the relay with the settings of the environment."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    port = int(os.environ.get("RELAY_PORT", "8788"))
    token = os.environ.get("RELAY_TOKEN", "")
    user_agent = os.environ.get("RELAY_USER_AGENT", "kalandra-main (https://github.com/xtraxion/Kalandra-DE)")
    if not token:
        LOGGER.warning("no token is set, so every request is answered")
    serve(port, token, user_agent)
