"""Zondex REST API client built on the Python standard library."""

import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Mapping, Optional

from ._version import __version__
from .errors import (
    ZondexAuthError,
    ZondexError,
    ZondexPaymentRequiredError,
    ZondexRateLimitError,
)

DEFAULT_BASE_URL = "https://zondex.io"
MAX_ENRICH_DOMAINS = 1000
EXPORT_FORMATS = ("csv", "jsonl")

#: Filter names accepted by count(), preview() and export().
FILTERS = frozenset(
    [
        "platform",
        "tech",
        "with",
        "without",
        "country",
        "mx",
        "mx_provider",
        "lang",
        "tld",
        "q",
        "keyword",
        "has_email",
        "has_role_email",
        "has_multiple_emails",
        "has_phone",
        "has_social",
        "has_linkedin",
        "has_instagram",
        "has_facebook",
        "has_twitter",
        "has_tiktok",
        "has_youtube",
        "has_github",
        "has_app_store",
        "has_play_store",
        "has_checkout",
        "has_pricing",
        "has_demo",
        "has_careers",
        "has_signup",
        "has_login",
        "has_docs",
        "has_blog",
        "business_country",
        "org",
        "org_source",
        "org_country",
        "place_country",
        "industry",
        "employees",
        "revenue",
        "crux",
        "pagerank",
        "harmonic",
    ]
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are reported as errors, so the API key is never sent to another URL."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _clean_filters(filters: Mapping[str, Any]) -> Dict[str, Any]:
    """Check names and convert values. The API ignores unknown names, which would widen a filter."""
    out: Dict[str, Any] = {}
    for raw_name, value in filters.items():
        name = raw_name[:-1] if raw_name.endswith("_") else raw_name  # with_ -> with
        if name not in FILTERS:
            raise ValueError(f"unknown filter {raw_name!r}, see zondex.FILTERS")
        if name in out:
            raise ValueError(f"filter {name!r} was given twice")
        if value is None:
            continue
        if isinstance(value, bool):
            value = int(value)
        elif isinstance(value, (list, tuple, set, frozenset)):
            value = ",".join(str(v) for v in value)
        out[name] = value
    return out


class ZondexClient:
    """Client for the Zondex REST API.

    ``api_key`` falls back to the ``ZONDEX_API_KEY`` environment variable. count() and preview()
    work without a key. Requests are never retried automatically, because some of them use credits.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30,
    ) -> None:
        self.api_key = (api_key or os.environ.get("ZONDEX_API_KEY") or "").strip() or None
        self.base_url = base_url.rstrip("/")
        if not self.base_url.startswith(("https://", "http://")):
            raise ValueError("base_url must start with https:// or http://")
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def __repr__(self) -> str:
        key = "set" if self.api_key else None
        return f"ZondexClient(base_url={self.base_url!r}, api_key={key})"

    def count(self, **filters: Any) -> Dict[str, Any]:
        """Exact number of websites that match the filters. Free, no key needed."""
        return self._request("GET", "/api/v1/count/", params=_clean_filters(filters))

    def preview(self, **filters: Any) -> Dict[str, Any]:
        """Fixed sample of up to 20 websites, emails partly hidden. Free, no key needed."""
        return self._request("GET", "/api/v1/preview/", params=_clean_filters(filters))

    def lookup(self, domain: str) -> Dict[str, Any]:
        """One domain: technologies, mail provider, DNS records and public contacts.

        Needs a key. Uses 1 credit per new domain in 24 hours; without credits contacts are masked.
        """
        return self._request("POST", "/api/v1/lookup/", body={"domain": domain})

    def enrich(self, domains: Iterable[str]) -> Dict[str, Any]:
        """All 40 fields for up to 1,000 domains. Needs a key, 1 credit per domain found."""
        if isinstance(domains, str):
            raise TypeError("domains must be a list of domain names, not a string")
        items: List[str] = list(domains)
        if not 1 <= len(items) <= MAX_ENRICH_DOMAINS:
            raise ValueError(f"domains must contain 1 to {MAX_ENRICH_DOMAINS} names per call")
        return self._request("POST", "/api/v1/enrich/", body={"domains": items})

    def export(self, filters: Mapping[str, Any], fmt: str = "csv", *, rows: int) -> Dict[str, Any]:
        """Create a CSV or JSONL file and return its ``download_url``. Needs a key.

        Uses 1 credit per row. ``rows`` is the most rows you want to pay for; the file is shorter
        if fewer websites match or the balance is lower. It is required on purpose, because the
        API would otherwise spend credits on every matching row.
        """
        if fmt not in EXPORT_FORMATS:
            raise ValueError("fmt must be 'csv' or 'jsonl'")
        if isinstance(rows, bool) or not isinstance(rows, int) or rows < 1:
            raise ValueError("rows must be a positive integer")
        body = {**_clean_filters(filters), "rows": rows, "format": fmt}
        return self._request("POST", "/api/v1/export/", body=body)

    def account(self) -> Dict[str, Any]:
        """Credit balance and plan of the key. Free."""
        return self._request("GET", "/api/v1/account/")

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Mapping[str, Any]] = None,
        body: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json", "User-Agent": f"zondex-python/{__version__}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as exc:
            with exc:
                raise _api_error(exc.code, exc.read(), exc.headers.get("Retry-After")) from None
        except (OSError, http.client.HTTPException) as exc:
            reason = getattr(exc, "reason", None) or exc
            raise ZondexError(f"request to {self.base_url} failed: {reason}") from exc
        payload = _parse(raw)
        if payload is None:
            raise ZondexError("the API returned a response that is not JSON", status)
        return payload


def _parse(raw: bytes) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(raw)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _api_error(status: int, raw: bytes, retry_header: Optional[str]) -> ZondexError:
    payload = _parse(raw) or {}
    code = payload.get("error")
    text = payload.get("message") or payload.get("detail") or code or "request failed"
    message = f"HTTP {status}: {text}"
    if status in (401, 403):
        return ZondexAuthError(message, status, code, payload)
    if status == 402:
        return ZondexPaymentRequiredError(message, status, code, payload)
    if status == 429:
        value = str(retry_header or payload.get("retry_after") or "")
        retry_after = int(value) if value.isdigit() else None
        return ZondexRateLimitError(message, status, code, payload, retry_after=retry_after)
    return ZondexError(message, status, code, payload)
