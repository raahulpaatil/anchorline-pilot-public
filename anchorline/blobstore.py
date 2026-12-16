"""Vercel Blob over its REST API (stdlib only), plus an in-memory twin for tests.

Protocol copied from the official @vercel/blob 2.9 client: PUT https://vercel.com/api/blob/?pathname=..., GET ?url=.. for
metadata, POST /delete, headers authorization / x-api-version / x-vercel-blob-access / x-allow-overwrite / x-if-match.
The token is the BLOB_READ_WRITE_TOKEN Vercel injects when a Blob store is connected to the project. It is never printed.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from . import config

API = "https://vercel.com/api/blob"
API_VERSION = "13"
TOKEN_ENV = "BLOB_READ_WRITE_TOKEN"


class BlobError(Exception):
    pass


class Conflict(BlobError):
    """The blob exists already (create-only put) or changed under us (if-match put): someone else got there first."""


def store_id(token):
    return token.split("_")[3] if token and token.count("_") >= 3 else ""


class Blob:
    def __init__(self, token=None, access=None):
        self.token = token or os.environ.get(TOKEN_ENV, "")
        self.access = access or os.environ.get("BLOB_ACCESS") or "public"
        if not self.token:
            raise BlobError(f"{TOKEN_ENV} is not set: connect a Blob store to the project in Vercel (Storage tab)")
        self.calls = 0

    def __repr__(self):                       # never expose the token
        return f"Blob(store={store_id(self.token)})"

    def public_base(self):
        return f"https://{store_id(self.token)}.{self.access}.blob.vercel-storage.com"

    def _req(self, method, path, body=None, headers=None, timeout=20, raw_url=None):
        self.calls += 1
        h = {"authorization": f"Bearer {self.token}", "x-api-version": API_VERSION}
        h.update(headers or {})
        req = urllib.request.Request(raw_url or (API + path), data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=config.ssl_context()) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except urllib.error.URLError as e:
            raise BlobError(f"{method} blob request failed: {e.reason}")

    @staticmethod
    def _json(status, data, what):
        try:
            return json.loads(data or b"{}")
        except ValueError:
            raise BlobError(f"{what}: HTTP {status}, unreadable answer")

    def head(self, pathname):
        """Metadata (url, etag, uploadedAt, size) or None if there is no such blob."""
        st, data, _ = self._req("GET", "?" + urllib.parse.urlencode({"url": pathname}))
        if st == 404:
            return None
        if st != 200:
            raise BlobError(f"head {pathname}: HTTP {st}")
        j = self._json(st, data, "head")
        return {"url": j["url"], "etag": j.get("etag", ""), "uploaded_at": j.get("uploadedAt", ""), "size": j.get("size", 0)}

    def get(self, meta):
        """Contents of the exact version `meta` describes. The etag in the query makes the CDN key unique to this
        version, so an older cached copy can never be served for a newer write."""
        url = meta["url"] + ("&" if "?" in meta["url"] else "?") + "v=" + urllib.parse.quote(meta.get("etag", ""))
        headers = {"authorization": f"Bearer {self.token}"} if self.access == "private" else {}
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20, context=config.ssl_context()) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise BlobError(f"read {meta['url'].split('?')[0]}: HTTP {e.code}")
        except urllib.error.URLError as e:
            raise BlobError(f"read failed: {e.reason}")

    def put(self, pathname, data, content_type="application/octet-stream", overwrite=True, if_match=None, cache_s=60):
        if isinstance(data, str):
            data = data.encode("utf-8")
        h = {"x-vercel-blob-access": self.access, "x-content-type": content_type, "x-add-random-suffix": "0",
             "x-allow-overwrite": "1" if (overwrite or if_match) else "0", "x-cache-control-max-age": str(cache_s)}
        if if_match:
            h["x-if-match"] = if_match
        st, body, _ = self._req("PUT", "/?" + urllib.parse.urlencode({"pathname": pathname}), data, h, timeout=25)
        if st in (409, 412):
            raise Conflict(f"put {pathname}: HTTP {st}")
        if st >= 400 and b"exist" in body.lower():
            raise Conflict(f"put {pathname}: already exists")
        if st != 200:
            raise BlobError(f"put {pathname}: HTTP {st} {body[:160]!r}")
        j = self._json(st, body, "put")
        return {"url": j["url"], "etag": j.get("etag", ""), "pathname": j.get("pathname", pathname)}

    def delete(self, url, if_match=None):
        h = {"content-type": "application/json"}
        if if_match:
            h["x-if-match"] = if_match
        st, body, _ = self._req("POST", "/delete", json.dumps({"urls": [url]}).encode(), h)
        if st in (409, 412):
            raise Conflict("delete: changed under us")
        if st != 200:
            raise BlobError(f"delete: HTTP {st}")


class MemBlob:
    """Same behaviour, in memory: create-only puts, if-match puts, versioned etags, uploaded_at."""
    access = "public"

    def __init__(self, base="https://teststore.public.blob.vercel-storage.com", clock=None):
        self.files, self.n, self.base, self.calls = {}, 0, base, 0
        self.clock = clock or (lambda: datetime.now(timezone.utc))      # tests pin it to the pilot's clock
        self.fail_put_for = set()             # tests: pathnames whose put raises BlobError

    def public_base(self):
        return self.base

    def _meta(self, p):
        d, etag, up = self.files[p]
        return {"url": f"{self.base}/{p}", "etag": etag, "uploaded_at": up, "size": len(d)}

    def head(self, pathname):
        return self._meta(pathname) if pathname in self.files else None

    def get(self, meta):
        p = meta["url"][len(self.base) + 1:].split("?")[0]
        return self.files[p][0]

    def put(self, pathname, data, content_type="", overwrite=True, if_match=None, cache_s=60):
        if pathname in self.fail_put_for:
            raise BlobError("simulated put failure")
        if isinstance(data, str):
            data = data.encode("utf-8")
        if pathname in self.files:
            if if_match is not None and self.files[pathname][1] != if_match:
                raise Conflict("etag mismatch")
            if if_match is None and not overwrite:
                raise Conflict("already exists")
        elif if_match is not None:
            raise Conflict("no such blob")
        self.n += 1
        self.files[pathname] = (data, f"etag{self.n}", self.clock().isoformat())
        self.calls += 1
        return self._meta(pathname) | {"pathname": pathname}

    def delete(self, url, if_match=None):
        p = url[len(self.base) + 1:].split("?")[0]
        if p in self.files:
            if if_match is not None and self.files[p][1] != if_match:
                raise Conflict("etag mismatch")
            del self.files[p]


def parse_time(s):
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return None
