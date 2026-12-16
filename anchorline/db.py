"""SQLite store. Everything the dashboard and reports show comes from here."""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(
  id TEXT PRIMARY KEY, name TEXT, kind TEXT, url TEXT,
  status TEXT,              -- followed | dropped | candidate
  status_reason TEXT, status_at TEXT,
  wins REAL DEFAULT 2, losses REAL DEFAULT 2,   -- Beta(2,2) prior => trust 0.5
  trades_n INTEGER DEFAULT 0, last_ok_at TEXT, last_items INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS source_log(
  id INTEGER PRIMARY KEY, at TEXT, source_id TEXT, event TEXT, detail TEXT, trust REAL);
CREATE TABLE IF NOT EXISTS news(
  id TEXT PRIMARY KEY, source_id TEXT, title TEXT, url TEXT, published_at TEXT,
  symbol TEXT, score REAL, direction TEXT, rationale TEXT, fetched_at TEXT,
  link_ok INTEGER, link_note TEXT, link_checked_at TEXT, acted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS trades(           -- one row per round trip
  id INTEGER PRIMARY KEY, symbol TEXT, source_id TEXT, news_id TEXT,
  reason TEXT, news_url TEXT, news_title TEXT, news_published_at TEXT,
  entry_order_id TEXT, entry_submitted_at TEXT, entry_date TEXT,
  entry_qty REAL, entry_price REAL, entry_filled_at TEXT, entry_notional REAL,
  exit_order_id TEXT, exit_submitted_at TEXT, exit_qty REAL, exit_price REAL,
  exit_filled_at TEXT, exit_reason TEXT, pnl REAL, pnl_pct REAL,
  status TEXT);        -- pending_entry | open | pending_exit | completed | cancelled
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY, job TEXT, day TEXT, started_at TEXT, ended_at TEXT,
  duration_s REAL, api_calls INTEGER, llm_tokens INTEGER, cost_usd REAL, ok INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS jobs_done(day TEXT, job TEXT, PRIMARY KEY(day, job));
CREATE TABLE IF NOT EXISTS emails(
  message_id TEXT PRIMARY KEY, direction TEXT, from_addr TEXT, to_addr TEXT, subject TEXT,
  body TEXT, at TEXT, trusted INTEGER, handled TEXT);
CREATE TABLE IF NOT EXISTS directives(
  id INTEGER PRIMARY KEY, email_id TEXT, at TEXT, raw TEXT, changes TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS equity(
  at TEXT, day TEXT, equity REAL, cash REAL, positions_value REAL);
CREATE TABLE IF NOT EXISTS reports(
  day TEXT PRIMARY KEY, sent_at TEXT, subject TEXT, body TEXT, quiet INTEGER);
CREATE TABLE IF NOT EXISTS plan(
  day TEXT, news_id TEXT, symbol TEXT, score REAL, note TEXT, PRIMARY KEY(day, news_id));
CREATE TABLE IF NOT EXISTS evidence(
  news_id TEXT, family TEXT, stance INTEGER, weight REAL, answered INTEGER, origin INTEGER,
  title TEXT, url TEXT, published_at TEXT, outlet TEXT, link_ok INTEGER, link_note TEXT,
  PRIMARY KEY(news_id, family));
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class DB:
    def __init__(self, path=None, script=None):
        self.path = path or config.DB_PATH
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            if script:                      # restore a previously saved state (see store.py)
                self.conn.executescript(script)
            self.conn.executescript(SCHEMA)
            for table, col, typ in (("trades", "catalyst_score", "REAL"), ("trades", "min_score", "REAL"),
                                    ("trades", "liquidity_note", "TEXT"), ("news", "exclusion", "TEXT"),
                                    ("emails", "folder", "TEXT"), ("news", "cx_state", "TEXT"),
                                    ("news", "cx_agree", "REAL"), ("news", "cx_note", "TEXT"),
                                    ("news", "cx_at", "TEXT")):
                try:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
                except sqlite3.OperationalError:
                    pass          # column already exists
            self.conn.commit()

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def x(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    # --- kv ---
    def kv_get(self, k, default=None):
        r = self.one("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r["v"]) if r else default

    def kv_set(self, k, v):
        self.x("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
               (k, json.dumps(v)))

    # --- jobs ---
    def job_done(self, day, job) -> bool:
        return self.one("SELECT 1 x FROM jobs_done WHERE day=? AND job=?", (day, job)) is not None

    def mark_job(self, day, job):
        self.x("INSERT OR IGNORE INTO jobs_done(day,job) VALUES(?,?)", (day, job))
