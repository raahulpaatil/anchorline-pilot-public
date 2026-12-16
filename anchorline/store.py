"""State is a plain-text SQL dump: a file in the repository for local runs, a blob in Vercel Blob when serverless.

Each run loads data/state.sql (a plain-text SQL dump, so git diffs are readable and small), works in memory,
and writes it back. The workflow commits it with the workflow's own token. Nothing here is secret: bodies of mail
from anyone other than the exact owner address are never stored, and no credential is ever written to the database.
"""
import os
from datetime import datetime, timedelta, timezone

from .db import DB

STATE_SQL = "state.sql"
STATE_JSON = "state.json"


def state_dir():
    return os.environ.get("ANCHORLINE_STATE_DIR", "data")


def load(dirpath=None):
    path = os.path.join(dirpath or state_dir(), STATE_SQL)
    script = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            script = f.read()
    return DB(":memory:", script=script)


def _prune(db):
    cut = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
    db.x("DELETE FROM news WHERE direction='none' AND fetched_at<?", (cut,))
    db.x("DELETE FROM kv WHERE k LIKE 'open_fail:%'")
    # Mail from anyone except the exact owner address is logged (who, subject, what we did) but the body is dropped.
    db.x("UPDATE emails SET body='[not stored]', subject='[not stored]', from_addr='[other sender]', "
         "to_addr='' WHERE trusted=0")


def from_text(text):
    return DB(":memory:", script=text or None)


def dump(db):
    """The whole state as a SQL text dump (after pruning what must never be stored)."""
    _prune(db)
    with db.lock:
        return "\n".join(db.conn.iterdump()) + "\n"


def save(db, dirpath=None):
    d = dirpath or state_dir()
    os.makedirs(d, exist_ok=True)
    text = dump(db)
    tmp = os.path.join(d, STATE_SQL + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, os.path.join(d, STATE_SQL))      # atomic: a killed run never leaves half a state file
