"""A lease on the tick, kept in Blob, so two calls at once can never both trade.

Create-only put (x-allow-overwrite: 0) lets exactly one caller take a free lock. A lock older than LEASE_S is taken over
with an if-match put, which again lets exactly one caller win. The lease is longer than a call can last (60 s), so a live
call's lock is never stolen; a crashed call's lock frees itself.
"""
import json
from datetime import datetime, timezone

from .blobstore import BlobError, Conflict, parse_time

PATH = "lock/tick.json"
LEASE_S = 75


def acquire(blob, owner, now=None):
    """Returns a handle (url, etag) if we hold the lock, else None (someone else is mid-tick)."""
    now = now or datetime.now(timezone.utc)
    body = json.dumps({"owner": owner, "at": now.isoformat()})
    h = blob.head(PATH)
    try:
        if h is None:
            r = blob.put(PATH, body, "application/json", overwrite=False, cache_s=60)
        else:
            up = parse_time(h["uploaded_at"])
            if up is not None and (now - up).total_seconds() < LEASE_S:
                return None
            r = blob.put(PATH, body, "application/json", if_match=h["etag"], cache_s=60)
    except Conflict:
        return None
    return {"url": r["url"], "etag": r["etag"]}


def release(blob, handle):
    try:
        blob.delete(handle["url"], if_match=handle["etag"])
    except (Conflict, BlobError):
        pass                      # someone took over after our lease ran out, or it is already gone: nothing to undo
