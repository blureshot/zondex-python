"""Exceptions raised by the Zondex client."""

from typing import Any, Dict, Optional


class ZondexError(Exception):
    """Base class for every error raised by the SDK.

    ``status_code`` is None when no HTTP response was received (DNS, TLS, timeout).
    ``code`` is the value of the ``error`` field in the response, ``response`` the parsed body.
    """

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        code: Optional[str] = None,
        response: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.response = response or {}


class ZondexAuthError(ZondexError):
    """HTTP 401 or 403: the API key is missing, invalid or revoked."""


class ZondexPaymentRequiredError(ZondexError):
    """HTTP 402: the credit balance does not cover the request. No credits were taken."""


class ZondexRateLimitError(ZondexError):
    """HTTP 429: rate limit or free lookup quota reached.

    ``retry_after`` is the number of seconds to wait, or None if the API did not state it.
    """

    def __init__(self, *args: Any, retry_after: Optional[int] = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.retry_after = retry_after
