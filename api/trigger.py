"""Scheduled trigger for the GitHub Actions tick.

Vercel Schedules calls this function (it has no public URL) on the same cron times the workflow used to own. It asks
GitHub to run the tick workflow, so the tick itself still runs in GitHub Actions and nothing about the trading code
changes. The token lives only in the Vercel environment: it needs Actions: read and write on this one repository.

No secret is ever logged. A failure answers with the status GitHub returned, and nothing else.
"""
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler

REPO = os.environ.get("GITHUB_REPO") or "raahulpaatil/anchorline-pilot-public"
WORKFLOW = os.environ.get("GITHUB_WORKFLOW") or "tick.yml"
REF = os.environ.get("GITHUB_REF_NAME") or "main"
TOKEN_ENV = "GITHUB_DISPATCH_TOKEN"
SECRET_ENV = "CRON_SECRET"      # Vercel sends its value as "Authorization: Bearer <CRON_SECRET>" on every invocation


def dispatch(token, repo=REPO, workflow=WORKFLOW, ref=REF, opener=urllib.request.urlopen, timeout=15):
    """Ask GitHub to run the workflow. Returns (status, body). Never raises for an HTTP error."""
    url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches"
    body = json.dumps({"ref": ref}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "anchorline-pilot-scheduler",
    })
    try:
        with opener(req, timeout=timeout) as r:
            return r.status, (r.read() or b"")[:200]
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")[:200]
    except urllib.error.URLError as e:
        return 0, str(e.reason).encode()[:200]


class handler(BaseHTTPRequestHandler):
    # Vercel Schedules reach a path target with POST; a person or curl would use GET. Both land in do_GET.
    def do_POST(self):
        self.do_GET()

    def do_GET(self):
        # A scheduled call carries x-vercel-cron; a browser always carries Referer or Origin. A browser request with no
        # cron header gets nothing: a stranger triggering a paper tick would only waste CI minutes, but there is no
        # reason to leave the door open.
        secret = (os.environ.get(SECRET_ENV) or "").strip()
        auth = (self.headers.get("Authorization") or "").strip()
        if secret and auth != f"Bearer {secret}":
            out = json.dumps({"ok": False, "note": "bad or missing cron secret"}).encode()
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        cron = self.headers.get("x-vercel-cron") or self.headers.get("X-Vercel-Cron")
        browserish = self.headers.get("Referer") or self.headers.get("Origin")
        if not secret and not cron and browserish:
            out = json.dumps({"ok": False, "note": "not a scheduled call"}).encode()
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        token = (os.environ.get(TOKEN_ENV) or "").strip()
        if not token:
            status, note = 503, f"{TOKEN_ENV} is not set"
        else:
            status, _gh = dispatch(token)
            note = "queued" if status == 204 else f"github said {status}"
        out = json.dumps({"ok": status == 204, "note": note, "workflow": WORKFLOW, "ref": REF}).encode()
        code = 200 if status == 204 else (status if 400 <= status < 600 else 502)
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
