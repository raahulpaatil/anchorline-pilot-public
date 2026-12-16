"""GET /api/tick  - one bounded scan-and-trade pass. Called every 15 minutes by an external pinger.

Auth: the shared secret TICK_TOKEN, sent as `Authorization: Bearer <token>` (preferred), `X-Tick-Token: <token>`,
or `?token=<token>`. Anything else gets 401. Safe to call twice at once: the second call returns 409 and does nothing.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from anchorline import serverless  # noqa: E402


def supplied_token(headers, query):
    auth = headers.get("authorization", "") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return headers.get("x-tick-token") or (query.get("token") or [""])[0]


class handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, sort_keys=True).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        expected = os.environ.get("TICK_TOKEN", "")
        if not expected:
            return self._send(503, {"status": "not_configured", "missing": ["TICK_TOKEN"]})
        if not serverless.token_ok(supplied_token(self.headers, q), expected):
            return self._send(401, {"status": "unauthorized"})
        try:
            code, summary = serverless.real_tick()
        except Exception as e:  # noqa: BLE001 - report the kind of failure, never a value
            code, summary = 500, {"status": "error", "type": type(e).__name__}
        self._send(code, summary)

    def log_message(self, *a):          # keep tokens in the query string out of the logs
        pass
