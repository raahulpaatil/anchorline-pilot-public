BEGIN TRANSACTION;
CREATE TABLE directives(
  id INTEGER PRIMARY KEY, email_id TEXT, at TEXT, raw TEXT, changes TEXT, note TEXT);
CREATE TABLE emails(
  message_id TEXT PRIMARY KEY, direction TEXT, from_addr TEXT, to_addr TEXT, subject TEXT,
  body TEXT, at TEXT, trusted INTEGER, handled TEXT, folder TEXT);
CREATE TABLE equity(
  at TEXT, day TEXT, equity REAL, cash REAL, positions_value REAL);
CREATE TABLE jobs_done(day TEXT, job TEXT, PRIMARY KEY(day, job));
CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE news(
  id TEXT PRIMARY KEY, source_id TEXT, title TEXT, url TEXT, published_at TEXT,
  symbol TEXT, score REAL, direction TEXT, rationale TEXT, fetched_at TEXT,
  link_ok INTEGER, link_note TEXT, link_checked_at TEXT, acted INTEGER DEFAULT 0, exclusion TEXT);
CREATE TABLE plan(
  day TEXT, news_id TEXT, symbol TEXT, score REAL, note TEXT, PRIMARY KEY(day, news_id));
CREATE TABLE reports(
  day TEXT PRIMARY KEY, sent_at TEXT, subject TEXT, body TEXT, quiet INTEGER);
CREATE TABLE runs(
  id INTEGER PRIMARY KEY, job TEXT, day TEXT, started_at TEXT, ended_at TEXT,
  duration_s REAL, api_calls INTEGER, llm_tokens INTEGER, cost_usd REAL, ok INTEGER, note TEXT);
CREATE TABLE source_log(
  id INTEGER PRIMARY KEY, at TEXT, source_id TEXT, event TEXT, detail TEXT, trust REAL);
CREATE TABLE sources(
  id TEXT PRIMARY KEY, name TEXT, kind TEXT, url TEXT,
  status TEXT,              -- followed | dropped | candidate
  status_reason TEXT, status_at TEXT,
  wins REAL DEFAULT 2, losses REAL DEFAULT 2,   -- Beta(2,2) prior => trust 0.5
  trades_n INTEGER DEFAULT 0, last_ok_at TEXT, last_items INTEGER DEFAULT 0);
CREATE TABLE trades(           -- one row per round trip
  id INTEGER PRIMARY KEY, symbol TEXT, source_id TEXT, news_id TEXT,
  reason TEXT, news_url TEXT, news_title TEXT, news_published_at TEXT,
  entry_order_id TEXT, entry_submitted_at TEXT, entry_date TEXT,
  entry_qty REAL, entry_price REAL, entry_filled_at TEXT, entry_notional REAL,
  exit_order_id TEXT, exit_submitted_at TEXT, exit_qty REAL, exit_price REAL,
  exit_filled_at TEXT, exit_reason TEXT, pnl REAL, pnl_pct REAL,
  status TEXT, catalyst_score REAL, min_score REAL, liquidity_note TEXT);
COMMIT;
