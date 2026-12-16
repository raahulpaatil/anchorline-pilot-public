"""GET /api/data  - where the dashboard's public JSON lives (the Blob store's public base URL). Not secret."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from anchorline import blobstore  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        sid = blobstore.store_id(os.environ.get(blobstore.TOKEN_ENV, ""))
        access = os.environ.get("BLOB_ACCESS") or "public"
        base = f"https://{sid}.{access}.blob.vercel-storage.com" if sid else None
        body = json.dumps({"base": base, "files": {"karthik": "export/state.json", "family": "export/state.family.json",
                                                    "anand": "export/state.anand.json"}}).encode()
        self.send_response(200 if base else 503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "public, max-age=300")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
