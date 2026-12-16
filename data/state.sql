BEGIN TRANSACTION;
CREATE TABLE directives(
  id INTEGER PRIMARY KEY, email_id TEXT, at TEXT, raw TEXT, changes TEXT, note TEXT);
CREATE TABLE emails(
  message_id TEXT PRIMARY KEY, direction TEXT, from_addr TEXT, to_addr TEXT, subject TEXT,
  body TEXT, at TEXT, trusted INTEGER, handled TEXT, folder TEXT);
INSERT INTO "emails" VALUES('<63c0b77b1b8c1f460047cdbf184840936417bfdc-20079894-111880109@google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:03:12.624579+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<Dlqcl_Ur2yH-xAd4BClYZQ@notifications.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:03:12.624709+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
CREATE TABLE equity(
  at TEXT, day TEXT, equity REAL, cash REAL, positions_value REAL);
CREATE TABLE jobs_done(day TEXT, job TEXT, PRIMARY KEY(day, job));
CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT);
INSERT INTO "kv" VALUES('imap_state','{"INBOX": 2, "SPAM": 0}');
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
INSERT INTO "runs" VALUES(1,'mail','2026-12-16','2026-12-16T09:03:10+00:00','2026-12-16T09:03:12.624866+00:00',1.908,0,0,2.54431065199999808e-04,1,'2 new mail, 0 directive(s)');
INSERT INTO "runs" VALUES(2,'mail','2026-12-16','2026-12-16T09:28:11+00:00','2026-12-16T09:28:12.008632+00:00',0.464,0,0,6.18315078666664e-05,0,'error: b''[ALERT] Invalid credentials (Failure)''');
CREATE TABLE source_log(
  id INTEGER PRIMARY KEY, at TEXT, source_id TEXT, event TEXT, detail TEXT, trust REAL);
CREATE TABLE sources(
  id TEXT PRIMARY KEY, name TEXT, kind TEXT, url TEXT,
  status TEXT,              -- followed | dropped | candidate
  status_reason TEXT, status_at TEXT,
  wins REAL DEFAULT 2, losses REAL DEFAULT 2,   -- Beta(2,2) prior => trust 0.5
  trades_n INTEGER DEFAULT 0, last_ok_at TEXT, last_items INTEGER DEFAULT 0);
INSERT INTO "sources" VALUES('sec_8k','SEC EDGAR current 8-K filings','sec','https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom','candidate','not yet probed','2026-12-16T08:42:14.358757+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_all','PR Newswire: all news releases','pr','https://www.prnewswire.com/rss/news-releases-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358864+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_earnings','PR Newswire: earnings','pr','https://www.prnewswire.com/rss/financial-services-latest-news/earnings-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358878+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('sec_6k','SEC EDGAR current 6-K filings (foreign issuers)','sec','https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=6-K&count=100&output=atom','candidate','not yet probed','2026-12-16T08:42:14.358909+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_dividends','PR Newswire: dividends','pr','https://www.prnewswire.com/rss/financial-services-latest-news/dividends-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358922+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_mna','PR Newswire: mergers and acquisitions','pr','https://www.prnewswire.com/rss/financial-services-latest-news/mergers-and-acquisitions-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358929+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_contracts','PR Newswire: contracts','pr','https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/contracts-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358935+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_fda','PR Newswire: FDA approvals','pr','https://www.prnewswire.com/rss/health-latest-news/fda-approval-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358941+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_health','PR Newswire: health and biotech','pr','https://www.prnewswire.com/rss/health-latest-news/health-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358946+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_finance','PR Newswire: financial services','pr','https://www.prnewswire.com/rss/financial-services-latest-news/financial-services-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358952+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_tech','PR Newswire: technology','pr','https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358957+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_energy','PR Newswire: energy','pr','https://www.prnewswire.com/rss/energy-latest-news/energy-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358963+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_industry','PR Newswire: industry and manufacturing','pr','https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/heavy-industry-manufacturing-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358968+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_auto','PR Newswire: automotive','pr','https://www.prnewswire.com/rss/automotive-transportation-latest-news/automotive-transportation-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358974+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_retail','PR Newswire: consumer and retail','pr','https://www.prnewswire.com/rss/consumer-products-retail-latest-news/consumer-products-retail-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358979+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_telecom','PR Newswire: telecommunications','pr','https://www.prnewswire.com/rss/telecommunications-latest-news/telecommunications-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358985+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_pharma','PR Newswire: pharmaceuticals','pr','https://www.prnewswire.com/rss/health-latest-news/medical-pharmaceuticals-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358991+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_devices','PR Newswire: medical devices','pr','https://www.prnewswire.com/rss/health-latest-news/medical-equipment-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358996+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_software','PR Newswire: software','pr','https://www.prnewswire.com/rss/technology-latest-news/computer-software-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359002+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_oil','PR Newswire: oil and gas','pr','https://www.prnewswire.com/rss/energy-latest-news/oil-energy-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359007+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_utilities','PR Newswire: utilities','pr','https://www.prnewswire.com/rss/energy-latest-news/utilities-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359013+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_banking','PR Newswire: banking','pr','https://www.prnewswire.com/rss/financial-services-latest-news/banking-financial-services-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359024+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_aero','PR Newswire: aerospace and defense','pr','https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/aerospace-defense-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359030+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_analyst','PR Newswire: analyst recommendations','pr','https://www.prnewswire.com/rss/financial-services-latest-news/analyst-recommendations-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359036+00:00',2.0,2.0,0,NULL,0);
CREATE TABLE trades(           -- one row per round trip
  id INTEGER PRIMARY KEY, symbol TEXT, source_id TEXT, news_id TEXT,
  reason TEXT, news_url TEXT, news_title TEXT, news_published_at TEXT,
  entry_order_id TEXT, entry_submitted_at TEXT, entry_date TEXT,
  entry_qty REAL, entry_price REAL, entry_filled_at TEXT, entry_notional REAL,
  exit_order_id TEXT, exit_submitted_at TEXT, exit_qty REAL, exit_price REAL,
  exit_filled_at TEXT, exit_reason TEXT, pnl REAL, pnl_pct REAL,
  status TEXT, catalyst_score REAL, min_score REAL, liquidity_note TEXT);
COMMIT;
