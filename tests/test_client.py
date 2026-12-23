import json
import os
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from zondex import (
    ZondexAuthError,
    ZondexClient,
    ZondexError,
    ZondexPaymentRequiredError,
    ZondexRateLimitError,
    __version__,
)


class Handler(BaseHTTPRequestHandler):
    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        self.server.requests.append(
            {
                "method": self.command,
                "path": urlsplit(self.path).path,
                "query": parse_qs(urlsplit(self.path).query),
                "headers": self.headers,
                "body": json.loads(raw) if raw else None,
            }
        )
        status, headers, body = self.server.reply
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _handle

    def log_message(self, *args):
        pass


class ClientTest(unittest.TestCase):
    """Runs the client against a local HTTP server, so real requests are checked."""

    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests = []
        self.reply({"ok": True})
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.client = ZondexClient("zv_live_test", base_url=self.base_url + "/", timeout=5)

    def reply(self, body, status=200, headers=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.server.reply = (status, headers or {}, raw)

    @property
    def last(self):
        return self.server.requests[-1]

    def test_count_sends_filters_and_headers(self):
        self.reply({"count": 7})
        result = self.client.count(
            platform="shopify", country=["US", "CA"], has_email=True, with_="Slick", mx=None
        )
        self.assertEqual(result["count"], 7)
        self.assertEqual((self.last["method"], self.last["path"]), ("GET", "/api/v1/count/"))
        self.assertEqual(
            self.last["query"],
            {"platform": ["shopify"], "country": ["US,CA"], "has_email": ["1"], "with": ["Slick"]},
        )
        self.assertEqual(self.last["headers"]["Authorization"], "Bearer zv_live_test")
        self.assertEqual(self.last["headers"]["User-Agent"], f"zondex-python/{__version__}")

    def test_preview(self):
        self.client.preview(platform="webflow", has_phone=False)
        self.assertEqual(self.last["path"], "/api/v1/preview/")
        self.assertEqual(self.last["query"], {"platform": ["webflow"], "has_phone": ["0"]})

    def test_unknown_and_duplicate_filters_are_rejected(self):
        with self.assertRaises(ValueError):
            self.client.count(plattform="shopify")
        with self.assertRaises(ValueError):
            self.client.export({"with": "Klaviyo", "with_": "Stripe"}, rows=1)
        self.assertEqual(self.server.requests, [])

    def test_lookup(self):
        self.client.lookup("buffer.com")
        self.assertEqual((self.last["method"], self.last["path"]), ("POST", "/api/v1/lookup/"))
        self.assertEqual(self.last["body"], {"domain": "buffer.com"})
        self.assertEqual(self.last["headers"]["Content-Type"], "application/json")

    def test_enrich(self):
        self.client.enrich(d for d in ("buffer.com", "typeform.com"))
        self.assertEqual(self.last["path"], "/api/v1/enrich/")
        self.assertEqual(self.last["body"], {"domains": ["buffer.com", "typeform.com"]})

    def test_enrich_input_limits(self):
        with self.assertRaises(TypeError):
            self.client.enrich("buffer.com")
        for domains in ([], ["a.com"] * 1001):
            with self.assertRaises(ValueError):
                self.client.enrich(domains)
        self.assertEqual(self.server.requests, [])

    def test_export(self):
        self.client.export({"platform": "shopify", "has_email": True}, fmt="jsonl", rows=500)
        self.assertEqual(self.last["path"], "/api/v1/export/")
        self.assertEqual(
            self.last["body"],
            {"platform": "shopify", "has_email": 1, "rows": 500, "format": "jsonl"},
        )

    def test_export_needs_explicit_rows(self):
        with self.assertRaises(TypeError):
            self.client.export({"platform": "shopify"})
        for rows in (0, -1, True, None):
            with self.assertRaises(ValueError):
                self.client.export({"platform": "shopify"}, rows=rows)
        with self.assertRaises(ValueError):
            self.client.export({"platform": "shopify"}, fmt="xlsx", rows=1)
        self.assertEqual(self.server.requests, [])

    def test_account(self):
        self.reply({"balance": 42})
        self.assertEqual(self.client.account(), {"balance": 42})
        self.assertEqual((self.last["method"], self.last["path"]), ("GET", "/api/v1/account/"))

    def test_api_key_sources(self):
        with mock.patch.dict(os.environ, {"ZONDEX_API_KEY": "zv_live_env"}):
            self.assertEqual(ZondexClient().api_key, "zv_live_env")
            self.assertEqual(ZondexClient("zv_live_arg").api_key, "zv_live_arg")
        with mock.patch.dict(os.environ, clear=True):
            ZondexClient(base_url=self.base_url).count()
        self.assertIsNone(self.last["headers"]["Authorization"])

    def test_repr_hides_key(self):
        self.assertNotIn("zv_live_test", repr(self.client))

    def test_auth_errors(self):
        for status in (401, 403):
            self.reply({"error": "verification_required", "message": "No key"}, status)
            with self.assertRaises(ZondexAuthError) as ctx:
                self.client.lookup("buffer.com")
            self.assertEqual(ctx.exception.status_code, status)
            self.assertEqual(ctx.exception.code, "verification_required")
            self.assertIn("No key", str(ctx.exception))

    def test_payment_required(self):
        self.reply({"error": "Not enough credits", "found": 3}, 402)
        with self.assertRaises(ZondexPaymentRequiredError) as ctx:
            self.client.enrich(["buffer.com"])
        self.assertEqual(ctx.exception.response["found"], 3)

    def test_rate_limit(self):
        self.reply({"error": "rate_limited", "detail": "Slow down"}, 429, {"Retry-After": "17"})
        with self.assertRaises(ZondexRateLimitError) as ctx:
            self.client.count()
        self.assertEqual(ctx.exception.retry_after, 17)
        self.reply({"error": "free_limit", "message": "Quota used"}, 429)
        with self.assertRaises(ZondexRateLimitError) as ctx:
            self.client.lookup("buffer.com")
        self.assertIsNone(ctx.exception.retry_after)

    def test_other_errors(self):
        self.reply(b"<html>Bad gateway</html>", 502)
        with self.assertRaises(ZondexError) as ctx:
            self.client.count()
        self.assertEqual(ctx.exception.status_code, 502)
        self.reply(b"not json")
        with self.assertRaises(ZondexError):
            self.client.count()

    def test_redirects_are_not_followed(self):
        self.reply(b"", 302, {"Location": self.base_url + "/elsewhere"})
        with self.assertRaises(ZondexError) as ctx:
            self.client.account()
        self.assertEqual(ctx.exception.status_code, 302)
        self.assertEqual(len(self.server.requests), 1)

    def test_network_errors(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with self.assertRaises(ZondexError) as ctx:
            ZondexClient(base_url=f"http://127.0.0.1:{port}", timeout=2).count()
        self.assertIsNone(ctx.exception.status_code)

    def test_timeout(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            with self.assertRaises(ZondexError):
                ZondexClient(base_url=url, timeout=0.2).count()

    def test_base_url_scheme(self):
        with self.assertRaises(ValueError):
            ZondexClient(base_url="file:///etc")


if __name__ == "__main__":
    unittest.main()
