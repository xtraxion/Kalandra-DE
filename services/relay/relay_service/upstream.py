"""Sends the requests of the app to the trade site, without the session of the user."""

from __future__ import annotations

import contextlib
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import IO, TYPE_CHECKING, Protocol, cast

if TYPE_CHECKING:
    from email.message import Message

LOGGER = logging.getLogger("relay")

# The relay passes these headers on to the trade site.
ALLOWED_REQUEST_HEADERS = frozenset({"accept", "content-type"})

# The relay answers with these headers, so the app can read the rate limits.
ALLOWED_RESPONSE_HEADERS = "x-rate-limit"

MAX_UPSTREAM_BODY = 8 * 1024 * 1024
UPSTREAM_TIMEOUT = 30

REDIRECT_STATUS = 300
LAST_REDIRECT_STATUS = 400


class Answer(Protocol):
    """The part of an answer of the trade site that the relay uses."""

    status: int
    headers: Message

    def read(self, amount: int) -> bytes: ...

    def close(self) -> None: ...


class Opener(Protocol):
    """The part of an opener that the relay uses."""

    def open(self, request: urllib.request.Request, timeout: float = ...) -> Answer: ...


@dataclass
class TradeRequest:
    """One request of the app, with the headers it wants to pass on."""

    host: str
    path: str
    method: str
    body: bytes
    headers: dict[str, str] = field(default_factory=lambda: cast("dict[str, str]", {}))
    user_agent: str = "kalandra-main"


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuses every redirect, so the trade site cannot send the relay elsewhere."""

    def redirect_request(  # noqa: PLR0913, PLR0917 - the signature of the base class
        self,
        req: urllib.request.Request,  # noqa: ARG002 - the base class names the arguments
        fp: IO[bytes],  # noqa: ARG002 - the base class names the arguments
        code: int,  # noqa: ARG002 - the base class names the arguments
        msg: str,  # noqa: ARG002 - the base class names the arguments
        headers: Message,  # noqa: ARG002 - the base class names the arguments
        newurl: str,  # noqa: ARG002 - the base class names the arguments
    ) -> None:
        """Returns no new request, which stops the redirect."""
        return


def build_opener() -> Opener:
    """Builds the opener of the relay, which follows no redirect."""
    return cast("Opener", urllib.request.build_opener(NoRedirectHandler()))


def keep_response_headers(headers: dict[str, str]) -> dict[str, str]:
    """Keeps the rate limit headers of the answer, and nothing else."""
    return {
        name: value
        for name, value in headers.items()
        if name.lower().startswith(ALLOWED_RESPONSE_HEADERS) or name.lower() == "retry-after"
    }


def read_capped(response: Answer) -> bytes:
    """Reads the body of the answer, and refuses a body that is too large."""
    body = response.read(MAX_UPSTREAM_BODY + 1)
    if len(body) > MAX_UPSTREAM_BODY:
        message = "the answer of the trade site is too large"
        raise ValueError(message)
    return body


def header_dict(headers: Message) -> dict[str, str]:
    """Reads the headers of an answer as a plain dictionary."""
    return dict(headers.items())


def answer_of(response: Answer) -> tuple[int, dict[str, str], bytes]:
    """Reads the status, the headers and the body of an answer."""
    status = response.status
    if REDIRECT_STATUS <= status < LAST_REDIRECT_STATUS:
        LOGGER.warning("the trade site answered with a redirect, which the relay does not follow")
        return 502, {}, b'{"error":"upstream redirect"}'
    body = read_capped(response)
    return status, header_dict(response.headers), body


def error_of(error: urllib.error.HTTPError) -> tuple[int, dict[str, str], bytes]:
    """Reads the status, the headers and the body of an error of the trade site."""
    status = error.code
    if REDIRECT_STATUS <= status < LAST_REDIRECT_STATUS:
        LOGGER.warning("the trade site answered with a redirect, which the relay does not follow")
        return 502, {}, b'{"error":"upstream redirect"}'
    try:
        body = read_capped(cast("Answer", error))
    except ValueError as too_large:
        LOGGER.warning("the answer of the trade site is too large: %s", too_large)
        return 502, {}, b'{"error":"upstream failure"}'
    return status, header_dict(error.headers), body


def forward(request: TradeRequest, opener: Opener | None = None) -> tuple[int, dict[str, str], bytes]:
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
    client = opener if opener is not None else build_opener()
    try:
        with contextlib.closing(client.open(outgoing, timeout=UPSTREAM_TIMEOUT)) as response:
            return answer_of(response)
    except urllib.error.HTTPError as error:
        with contextlib.closing(error):
            return error_of(error)
    except Exception as error:  # noqa: BLE001 - a network failure must not stop the relay
        LOGGER.warning("error forwarding %s%s: %s", request.host, request.path, error)
        return 502, {}, b'{"error":"upstream failure"}'
