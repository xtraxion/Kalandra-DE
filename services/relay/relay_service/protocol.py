"""Checks the parts of an incoming request that the relay must refuse."""

from __future__ import annotations

import base64
import binascii
import hmac
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from email.message import Message

MAX_BODY: Final = 2 * 1024 * 1024
REQUEST_TIMEOUT: Final = 15
ALLOWED_METHODS: Final = frozenset({"GET", "POST"})
TRADE_PATH_PREFIX: Final = "/api/trade2/"

# A path may hold a query string, so the checks look at the part before the question mark.
_TRAVERSAL_MARKERS: Final = ("..", "%2e", "%2f", "%5c", "\\")


class RequestError(Exception):
    """A request the relay refuses, with the status to answer with."""

    def __init__(self, status: int, reason: str) -> None:
        """Keeps the status and the reason of the refusal."""
        super().__init__(reason)
        self.status = status
        self.reason = reason


def parse_content_length(headers: Message) -> int:
    """Reads the length of the body, and refuses a request without a usable one."""
    if headers.get("transfer-encoding") is not None:
        raise RequestError(400, "transfer-encoding is not allowed")
    values = headers.get_all("content-length") or []
    if not values:
        raise RequestError(411, "content-length is missing")
    if len(values) != 1:
        raise RequestError(400, "content-length is given more than once")
    value = values[0].strip()
    if not value.isdigit():
        raise RequestError(400, "content-length is not a number")
    length = int(value)
    if length > MAX_BODY:
        raise RequestError(413, "the body is too large")
    return length


def is_allowed_method(method: str) -> bool:
    """Whether the relay forwards this method."""
    return method.upper() in ALLOWED_METHODS


def is_safe_path(path: str) -> bool:
    """Whether the path stays below the trade paths of the trade site."""
    if not path.startswith(TRADE_PATH_PREFIX):
        return False
    without_query = path.split("?", 1)[0]
    lowered = without_query.lower()
    if any(marker in lowered for marker in _TRAVERSAL_MARKERS):
        return False
    if any(character < " " or character == "\x7f" for character in without_query):
        return False
    return all(segment not in {".", ".."} for segment in without_query.split("/"))


def is_base64(value: object) -> bool:
    """Whether the value is a body the app sends base64 encoded."""
    if not isinstance(value, str):
        return False
    try:
        base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return False
    return True


def decode_body(value: object) -> bytes:
    """Reads the body of the request, which the app sends base64 encoded.

    A body that is not base64 gives no bytes, so the caller checks it first.
    """
    if not isinstance(value, str):
        return b""
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return b""


def token_matches(expected: str, given: str | None) -> bool:
    """Whether the request holds the token of the relay."""
    if not expected or given is None:
        return False
    return hmac.compare_digest(expected, given)
