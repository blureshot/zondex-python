"""Official Python SDK for the Zondex website technology API."""

from ._version import __version__
from .client import FILTERS, ZondexClient
from .errors import (
    ZondexAuthError,
    ZondexError,
    ZondexPaymentRequiredError,
    ZondexRateLimitError,
)

__all__ = [
    "FILTERS",
    "ZondexAuthError",
    "ZondexClient",
    "ZondexError",
    "ZondexPaymentRequiredError",
    "ZondexRateLimitError",
    "__version__",
]
