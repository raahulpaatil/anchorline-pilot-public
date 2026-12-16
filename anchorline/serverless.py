"""One tick as a Vercel function call: lock, load state from Blob, one bounded pass, save, publish, unlock.

Everything the call needs comes from environment variables (names in .env.example). Nothing here prints a secret.
"""
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone

from . import config, export, scheduler, store
from .blobstore import BlobError, Conflict
from . import lock as locklib
from .broker import AlpacaPaper, BrokerError
from .budget import Budget
from .engine import Pilot
from .mailer import open_mailbox
from .net import Http

STATE_PATH = "state/state.sql"
PUBLISH = {"karthik": "export/state.json", "family": "export/state.family.json", "anand": "export/state.anand.json"}
CALL_BUDGET_S = 48.0          # Vercel Hobby stops a function at 60 s; the rest is for saving state and publishing
REQUIRED = ["ALPACA_KEY_ID", "ALPACA_SECRET_KEY", "TICK_TOKEN"]


def missing_config(env=None):
    env = os.environ if env is None else env
    return [k for k in REQUIRED if not env.get(k)] + ([] if (env.get("BLOB_READ_WRITE_TOKEN") or env.get("_TEST_BLOB")) else ["BLOB_READ_WRITE_TOKEN"])


def token_ok(supplied, expected):
    """Constant-time comparison; an unset expected token never matches anything."""
    return bool(expected) and bool(supplied) and hmac.compare_digest(str(supplied).encode(), str(expected).encode())


def load_state(blob):
    meta = blob.head(STATE_PATH)
    if meta is None:
        return store.from_text(None), None
    return store.from_text(blob.get(meta).decode("utf-8")), meta["etag"]


def save_state(blob, db, etag):
    """Write the state back only if nobody changed it since we read it (we also hold the lock, so this is belt and braces)."""
    text = store.dump(db)
    r = blob.put(STATE_PATH, text, "text/plain", if_match=etag) if etag else \
        blob.put(STATE_PATH, text, "text/plain", overwrite=False)
    return r["etag"]


def publish(blob, db, now):
    """The public JSON, one file per view, in Blob. The dashboard reads these from the store's public URL."""
    full = export.build(db, now)
    head = {"generated_at": full["generated_at"], "demo": full["demo"]}
    for view, path in PUBLISH.items():
        blob.put(path, json.dumps({**head, view: full[view]}, sort_keys=True, default=str), "application/json",
                 overwrite=True, cache_s=60)


def run_tick(blob, broker, mailbox, http_factory, now=None, budget_s=CALL_BUDGET_S, resolver=None):
    """Returns (http_status, summary dict). Safe to call twice at once: the second caller gets 409 and does nothing."""
    t0 = time.monotonic()
    now = now or datetime.now(timezone.utc)
    handle = locklib.acquire(blob, uuid.uuid4().hex[:12], now)
    if handle is None:
        return 409, {"status": "busy", "detail": "another tick holds the lock"}
    etag, db, summary, code = None, None, {}, 200
    try:
        db, etag = load_state(blob)
        budget = Budget(budget_s - (time.monotonic() - t0))
        http = http_factory(budget)
        try:
            acct = broker.account()                      # preflight: a bad key or a non-paper host stops here
        except BrokerError as e:
            return 502, {"status": "alpaca_auth_or_connection_failed", "detail": str(e)[:200]}
        before = (db.one("SELECT COALESCE(MAX(id),0) m FROM runs") or {"m": 0})["m"]
        pilot = Pilot(db, broker, http, mailbox, resolver, budget=budget)
        last_saved = [time.monotonic()]

        def checkpoint(urgent=False):
            nonlocal etag
            if urgent or time.monotonic() - last_saved[0] > 15:      # an order is about to leave: persist first
                etag = save_state(blob, db, etag)
                last_saved[0] = time.monotonic()
        pilot.checkpoint = checkpoint
        scheduler.tick(pilot, now)
        runs = db.q("SELECT job,ok,duration_s,note FROM runs WHERE id>? ORDER BY id", (before,))
        failed = [r for r in runs if not r["ok"]]
        summary = {"status": "ok" if not failed else "jobs_failed", "jobs": [r["job"] for r in runs],
                   "failed": [{"job": r["job"], "note": r["note"]} for r in failed],
                   "equity": round(acct["equity"], 2), "mailbox": bool(getattr(mailbox, "enabled", True)),
                   "budget_left_s": round(budget.left(), 1)}
        code = 200 if not failed else 207
    except Conflict as e:
        code, summary = 409, {"status": "state_changed_under_us", "detail": str(e)[:120]}
        db = None                                         # never overwrite someone else's newer state
    except BlobError as e:
        code, summary = 503, {"status": "blob_error", "detail": str(e)[:160]}
        db = None
    finally:
        try:
            if db is not None:
                etag = save_state(blob, db, etag)
                publish(blob, db, now)
        except (BlobError, Conflict) as e:
            code, summary = 503, {"status": "could_not_save_state", "detail": str(e)[:160]}
        finally:
            locklib.release(blob, handle)
    summary["elapsed_s"] = round(time.monotonic() - t0, 1)
    return code, summary


def real_tick(now=None):
    from .blobstore import Blob
    gone = missing_config()
    if gone:
        return 500, {"status": "not_configured", "missing": gone}        # names only, never values
    return run_tick(Blob(), AlpacaPaper(), open_mailbox(), lambda b: Http(b), now)
