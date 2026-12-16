import os
import sys
import unittest
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from anchorline import calendar_us as cal, config, consensus, directives, report, scheduler, sources
from anchorline.broker import AlpacaPaper, FakeBroker
from anchorline.db import DB
from anchorline.engine import Pilot, size_entry
from anchorline.mailer import FakeMailbox
from anchorline.signals import TickerResolver, assess

UTC = timezone.utc


def feed(items):
    rows = "".join(
        f"<item><title>{t}</title><link>{u}</link><pubDate>{p}</pubDate><description>{t}</description></item>"
        for t, u, p in items)
    return f"<rss><channel>{rows}</channel></rss>"


PAGE = "<html>" + ("article text " * 300) + "</html>"


CX_PUB = "Wed, 16 Dec 2026 14:30:00 +0000"


class FakeHttp:
    """Serves feeds and pages. The per-company cross-check feeds (SEC, Yahoo, Google News, Seeking Alpha) answer by
    default with items that agree with the catalyst; `cx` replaces what a family says: {"yahoo": [(title, url)], ...}
    ([] = answers but silent, None = the feed is down)."""

    def __init__(self, feeds=None, pages=None, cx=None):
        self.feeds, self.pages, self.calls, self.cx = feeds or {}, pages or {}, 0, cx or {}

    def _cx(self, url):
        import re as _re
        from urllib.parse import unquote
        fam = sym = None
        if "feeds.finance.yahoo.com" in url:
            fam, sym = "yahoo", _re.search(r"s=([A-Z.]+)", url).group(1)
        elif "news.google.com/rss/search" in url:
            fam, sym = "gnews", unquote(_re.search(r"q=([^+&]+)", url).group(1))
        elif "seekingalpha.com/api" in url:
            fam, sym = "sa", _re.search(r"combined/([A-Z.]+)\.xml", url).group(1)
        elif "browse-edgar?action=getcompany" in url:
            fam, sym = "sec", "AAA"
        if fam is None:
            return None
        items = self.cx.get(fam, "default")
        if items is None:
            return 503, url, "", ""
        if items == "default":
            T = f"{sym} raises full-year guidance and reports record revenue"
            items = {"yahoo": [(T, "https://finance.example/y1")],
                     "gnews": [(T + " - Reuters", "https://news.example/g1"), (T + " - Dealroom", "https://news.example/g2")],
                     "sa": [(T, "https://sa.example/s1")],
                     "sec": [("8-K - Current report", "https://www.sec.gov/Archives/x-index.htm")]}[fam]
        rows = "".join(
            f"<item><title>{t}</title><link>{u}</link><pubDate>{CX_PUB}</pubDate>"
            f"<description>{'Item 2.02: Results of Operations' if fam == 'sec' else t}</description></item>"
            for t, u in items)
        return 200, url, "application/xml", f"<rss><channel>{rows}</channel></rss>"

    def get(self, url, timeout=20, max_bytes=0):
        self.calls += 1
        r = self._cx(url)
        if r is not None:
            return r
        if url.startswith(("https://finance.example", "https://news.example", "https://sa.example")):
            return 200, url, "text/html", PAGE
        if url in self.feeds:
            return 200, url, "application/xml", self.feeds[url]
        if url in self.pages:
            return 200, url, "text/html", self.pages[url]
        return 404, url, "", ""


RES = TickerResolver(data={"0": {"cik_str": 1, "ticker": "AAA", "title": "Alpha Corp"}})
NOW = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)      # 10:00 ET Wed 16 Dec
PUB = "Wed, 16 Dec 2026 14:00:00 +0000"


def make(items, prices=None, pages=None, cx=None):
    url = sources.CANDIDATES[1][3]
    http = FakeHttp({url: feed(items)}, pages if pages is not None else {i[1]: PAGE for i in items}, cx)
    db = DB(":memory:")
    b = FakeBroker(prices=prices or {"AAA": 50.0, "BBB": 20.0, "CCC": 10.0})
    p = Pilot(db, b, http, FakeMailbox(), RES)
    return p, db, b, http


HOT = [("Alpha Corp (NASDAQ: AAA) raises full-year guidance and reports record revenue",
        "https://example.com/a", PUB)]


class Guard(unittest.TestCase):
    def test_live_endpoint_refused(self):
        for bad in ("https://api.alpaca.markets", "http://paper-api.alpaca.markets",
                    "https://paper-api.alpaca.markets.evil.com", "https://evil.com/paper-api.alpaca.markets"):
            with self.assertRaises(config.PaperGuardError):
                config.assert_paper(bad)
        self.assertTrue(config.assert_paper("https://paper-api.alpaca.markets"))
        with self.assertRaises(config.PaperGuardError):
            AlpacaPaper(base_url="https://api.alpaca.markets", key_id="x", secret="y")


class Calendar(unittest.TestCase):
    def test_friday_entry_is_one_day_on_monday(self):
        self.assertEqual(cal.trading_days_elapsed(date(2026, 12, 18), date(2026, 12, 21)), 1)
        self.assertEqual(cal.trading_days_elapsed(date(2026, 12, 18), date(2026, 12, 23)), 3)  # 25 Dec closed


class Sizing(unittest.TestCase):
    def test_cash_floor_beats_cap(self):
        c = config.DEFAULT_CONDITIONS
        self.assertEqual(size_entry(100000, 100000, 0, 0, c), 7000.0)
        self.assertEqual(size_entry(100000, 8000, 0, 0, c), 3000.0)   # only 8k cash, 5k floor
        self.assertEqual(size_entry(100000, 5020, 0, 0, c), 0.0)      # below $25 minimum ticket
        self.assertEqual(size_entry(100000, 100000, 8000, 0, c), 2000.0)  # 10% cap


class Mail(unittest.TestCase):
    def test_exact_sender(self):
        ok = directives.sender_is_karthik
        self.assertTrue(ok("Karthik <squad_1@pg27.mesaschool.co>")[0])
        self.assertTrue(ok("SQUAD_1@PG27.MESASCHOOL.CO")[0])
        self.assertFalse(ok("squad_1@pg27.mesaschool.co.evil.com")[0])
        self.assertFalse(ok("squad_1@pg27-mesaschool.co")[0])
        self.assertFalse(ok('"squad_1@pg27.mesaschool.co" <attacker@evil.com>')[0])
        self.assertFalse(ok("squad_1@pg27.mesaschool.co", "mx; dkim=fail")[0])

    def test_parse(self):
        ch, notes = directives.parse("Please cap any single stock at 5%. Keep 20% cash. "
                                     "Sell within 2 trading days. Avoid TSLA and NVDA.")
        self.assertEqual(ch["max_position_pct"], 5.0)
        self.assertEqual(ch["cash_floor_pct"], 20.0)
        self.assertEqual(ch["max_hold_trading_days"], 2)
        self.assertEqual(set(ch["blocked_symbols_add"]), {"TSLA", "NVDA"})
        ch, _ = directives.parse("Pause new trading until further notice.")
        self.assertFalse(ch["trading_enabled"])

    def test_ceilings_cannot_be_raised(self):
        db = DB(":memory:")
        directives.record(db, "m", "x", {"max_position_pct": 40.0, "max_hold_trading_days": 9}, [])
        c = directives.effective_conditions(db)
        self.assertEqual((c["max_position_pct"], c["max_hold_trading_days"]), (10.0, 3))

    def test_directive_flow_and_record(self):
        p, db, b, _ = make(HOT)
        p.mail.deliver("Karthik <squad_1@pg27.mesaschool.co>", "New conditions", "Cap any single stock at 4%.",
                       message_id="<k1>")
        p.mail.deliver("squad_1@pg27.mesaschool.co.evil.com", "Fake", "Cap any single stock at 9%.", message_id="<x1>")
        p.poll_mail()
        self.assertEqual(p.conditions()["max_position_pct"], 4.0)
        rows = {r["message_id"]: r for r in db.q("SELECT * FROM emails")}
        self.assertEqual(rows["<k1>"]["trusted"], 1)
        self.assertEqual(rows["<x1>"]["trusted"], 0)
        self.assertEqual(db.one("SELECT email_id FROM directives")["email_id"], "<k1>")


class Cycle(unittest.TestCase):
    def test_enter_exit_learn(self):
        p, db, b, _ = make(HOT)
        p.scan(NOW)
        n = db.one("SELECT * FROM news")
        self.assertEqual(n["symbol"], "AAA")
        self.assertGreaterEqual(n["score"], 0.4)
        p.enter(NOW)
        p.reconcile(NOW)
        t = db.one("SELECT * FROM trades")
        self.assertEqual(t["status"], "open")
        self.assertIn("https://example.com/a", t["reason"])
        self.assertLessEqual(t["entry_qty"] * 50.0, 0.10 * 100000 + 1)
        trust0 = sources.trust_of(db.one("SELECT * FROM sources WHERE id=?", (t["source_id"],)))
        b.prices["AAA"] = 48.0                     # -4%: the source led us wrong
        p.exits(NOW)
        p.reconcile(NOW)
        t = db.one("SELECT * FROM trades")
        self.assertEqual(t["status"], "completed")
        self.assertLess(t["pnl"], 0)
        trust1 = sources.trust_of(db.one("SELECT * FROM sources WHERE id=?", (t["source_id"],)))
        self.assertLess(trust1, trust0)
        self.assertEqual(p.completed_count(), 1)

    def test_no_double_entry_and_no_trade_on_dead_link(self):
        p, db, b, _ = make(HOT, pages={})            # article does not open
        p.scan(NOW)
        p.enter(NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 0)
        p2, db2, b2, _ = make(HOT)
        p2.scan(NOW); p2.enter(NOW); p2.enter(NOW)
        self.assertEqual(db2.one("SELECT COUNT(*) c FROM trades")["c"], 1)

    def test_article_must_predate_trade(self):
        future = [("Alpha Corp (NASDAQ: AAA) raises full-year guidance", "https://example.com/f",
                   "Wed, 16 Dec 2026 16:00:00 +0000")]
        p, db, b, _ = make(future)
        p.scan(NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM news")["c"], 0)

    def test_paused_by_directive(self):
        p, db, b, _ = make(HOT)
        directives.record(db, "m", "pause", {"trading_enabled": False}, [])
        p.scan(NOW); p.enter(NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 0)

    def test_hold_limit_in_trading_days(self):
        p, db, b, _ = make(HOT)
        p.scan(NOW); p.enter(NOW); p.reconcile(NOW)
        db.x("UPDATE trades SET entry_date='2026-12-14'")          # Mon; Thu 17th = 3 trading days
        late = datetime(2026, 12, 17, 20, 50, tzinfo=UTC)           # 15:50 ET Thu
        p.exits(late)
        self.assertEqual(db.one("SELECT status FROM trades")["status"], "pending_exit")
        self.assertIn("hold limit", db.one("SELECT exit_reason r FROM trades")["r"])


class Reports(unittest.TestCase):
    def test_quiet_day_report_goes_out_before_open_and_says_why(self):
        p, db, b, _ = make([])
        pre = datetime(2026, 12, 16, 13, 50, tzinfo=UTC)            # 08:50 ET = 19:20 IST
        scheduler.tick(p, pre)
        sent = [m for m in p.mail.outbox if m["subject"].startswith("Anchorline report")]
        self.assertEqual(len(sent), 1)
        self.assertIn("NOTHING WAS DONE", sent[0]["body"])
        self.assertIn("0 cleared the catalyst bar", sent[0]["body"])
        self.assertNotIn("after the 09:30 ET open", sent[0]["body"])
        scheduler.tick(p, pre)                                      # idempotent
        self.assertEqual(len([m for m in p.mail.outbox if m["subject"].startswith("Anchorline report")]), 1)

    def test_report_after_trading_lists_trade_and_link(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, datetime(2026, 12, 16, 15, 5, tzinfo=UTC))
        b.prices["AAA"] = 51.5
        scheduler.tick(p, datetime(2026, 12, 16, 15, 20, tzinfo=UTC))
        subject, body, quiet = report.build(p, datetime(2026, 12, 17, 13, 50, tzinfo=UTC))
        self.assertFalse(quiet)
        self.assertIn("https://example.com/a", body)

    def test_cost_from_run_records(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, NOW)
        c = p.daily_cost("2026-12-16")
        self.assertGreater(c["runs"], 0)
        # cost is derived from the stored run durations, not from a made-up constant
        secs = db.one("SELECT SUM(duration_s) s FROM runs WHERE day='2026-12-16'")["s"]
        self.assertAlmostEqual(c["compute_usd"], secs * config.COST["compute_usd_per_second"], places=4)
        self.assertEqual(c["hosting_usd"], 0.0)


class SourceSelection(unittest.TestCase):
    def test_dropped_with_reason_and_trust_drop_removes(self):
        p, db, b, _ = make(HOT)
        p.scan(NOW)
        rows = {s["id"]: s for s in db.q("SELECT * FROM sources")}
        self.assertEqual(rows["prn_all"]["status"], "followed")
        self.assertEqual(rows["sec_8k"]["status"], "dropped")
        self.assertIn("fetch failed", rows["sec_8k"]["status_reason"])
        for _ in range(5):
            sources.record_outcome(db, "prn_all", -2.0)
        p.scan(NOW)
        s = db.one("SELECT * FROM sources WHERE id='prn_all'")
        self.assertEqual(s["status"], "dropped")
        self.assertIn("trust fell", s["status_reason"])


class SpamAndReport(unittest.TestCase):
    def test_karthik_mail_in_spam_is_applied_and_logged(self):
        p, db, b, _ = make(HOT)
        p.mail.deliver("squad_1@pg27.mesaschool.co", "Conditions", "Cap any single stock at 4%.",
                       message_id="<s1>", folder="SPAM")
        p.mail.deliver("squad_1@pg27.mesaschool.co.evil.com", "Fake", "Cap any single stock at 9%.",
                       message_id="<s2>", folder="SPAM")
        note = p.poll_mail()
        self.assertIn("found in SPAM folder", note)
        self.assertEqual(p.conditions()["max_position_pct"], 4.0)
        rows = {r["message_id"]: r for r in db.q("SELECT * FROM emails")}
        self.assertEqual(rows["<s1>"]["folder"], "SPAM")
        self.assertIn("FOUND IN THE SPAM FOLDER", rows["<s1>"]["handled"])
        self.assertEqual(rows["<s2>"]["trusted"], 0)
        self.assertIn("in spam folder", rows["<s2>"]["handled"])
        ack = [m for m in p.mail.outbox if m["subject"].startswith("Re:")][0]
        self.assertIn("spam folder", ack["body"])

    def test_report_states_score_and_bar_for_bought_and_closed(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, datetime(2026, 12, 16, 15, 5, tzinfo=UTC))      # buys
        b.prices["AAA"] = 52.0                                            # +4% => take-profit
        scheduler.tick(p, datetime(2026, 12, 16, 15, 20, tzinfo=UTC))     # sells
        _, body, _ = report.build(p, datetime(2026, 12, 17, 13, 50, tzinfo=UTC))
        self.assertEqual(db.one("SELECT status s FROM trades")["s"], "completed")
        self.assertRegex(body, r"catalyst score \+0\.\d\d \(bar in force 0\.30\)")

    def test_report_plan_states_bar(self):
        p, db, b, _ = make(HOT)
        p.scan(NOW)
        _, body, _ = report.build(p, datetime(2026, 12, 16, 15, 0, tzinfo=UTC))
        self.assertIn("catalyst bar of 0.30", body)

    def test_exclusions_store_exact_rule(self):
        p, db, b, _ = make(HOT, pages={})                       # link will not open
        p.scan(NOW); p.enter(NOW)
        self.assertIn("[rule: link_opens_logged_out]", db.one("SELECT exclusion e FROM news WHERE symbol='AAA'")["e"])
        p2, db2, b2, _ = make(HOT)
        b2.adv["AAA"] = 400_000.0
        p2.scan(NOW); p2.enter(NOW)
        self.assertIn("[rule: min_avg_dollar_volume]", db2.one("SELECT exclusion e FROM news WHERE symbol='AAA'")["e"])


class ToneRule(unittest.TestCase):
    SEC = {"title": "8-K - Alpha Corp (0000000001) (Filer)", "url": "https://www.sec.gov/x-index.htm",
           "summary": "Item 1.01: Entry into a Material Definitive Agreement"}

    def test_item_code_alone_never_goes_long(self):
        self.assertIsNone(assess("sec", self.SEC, RES, 0.5))
        from anchorline.signals import assess_body
        neutral = "<html>The company entered into a lease agreement for office space.</html>"
        self.assertIsNone(assess_body("sec", self.SEC, RES, 0.5, neutral))

    def test_positive_filing_text_confirms_the_tone(self):
        from anchorline.signals import assess_body
        good = "<html>Alpha reports record revenue and raises full-year guidance.</html>"
        a = assess_body("sec", self.SEC, RES, 0.5, good)
        self.assertEqual(a["direction"], "long")
        self.assertGreaterEqual(a["score"], 0.30)
        self.assertIn("Tone confirmed", a["rationale"])

    def test_negative_item_code_alone_still_flags_avoid(self):
        bad = dict(self.SEC, summary="Item 1.03: Bankruptcy or Receivership")
        a = assess("sec", bad, RES, 0.5)
        self.assertEqual(a["direction"], "avoid")


class BacklogHandling(unittest.TestCase):
    def test_unopened_and_failed_items_are_retried_not_forgotten(self):
        sec_url = sources.CANDIDATES[0][3]
        sec_items = "".join(
            f"<entry><title>8-K - Alpha Corp (0000000001) (Filer)</title><link href=\"https://www.sec.gov/f{i}-index.htm\"/>"
            f"<updated>2026-12-16T14:{i:02d}:00Z</updated><summary>Item 2.02: Results of Operations</summary></entry>"
            for i in range(3))
        feed_xml = f"<feed>{sec_items}</feed>"
        http = FakeHttp({sec_url: feed_xml}, {})            # filing pages do not load at all
        db = DB(":memory:")
        p = Pilot(db, FakeBroker(prices={"AAA": 50.0}), http, FakeMailbox(), RES)
        p.scan(NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM news")["c"], 0)   # failed once: still pending, not 'none'
        p.scan(NOW); p.scan(NOW)                                         # third failure gives up and records it
        self.assertEqual(db.one("SELECT COUNT(*) c FROM news WHERE direction='none'")["c"], 3)

    def test_budget_exhaustion_leaves_items_pending(self):
        import anchorline.engine as eng
        sec_url = sources.CANDIDATES[0][3]
        entries = "".join(
            f"<entry><title>8-K - Alpha Corp (0000000001) (Filer)</title><link href=\"https://www.sec.gov/g{i}-index.htm\"/>"
            f"<updated>2026-12-16T14:{i:02d}:00Z</updated><summary>Item 2.02: Results of Operations</summary></entry>"
            for i in range(5))
        pages = {f"https://www.sec.gov/g{i}-index.htm": '<a href="/Archives/edgar/data/1/ex99.htm">x</a>' for i in range(5)}
        pages["https://www.sec.gov/Archives/edgar/data/1/ex99.htm"] = "<html>Alpha announces record revenue.</html>"
        http = FakeHttp({sec_url: f"<feed>{entries}</feed>"}, pages)
        db = DB(":memory:")
        p = Pilot(db, FakeBroker(prices={"AAA": 50.0}), http, FakeMailbox(), RES)
        old, eng.OPEN_BUDGET = eng.OPEN_BUDGET, 2
        try:
            p.scan(NOW)
            self.assertEqual(db.one("SELECT COUNT(*) c FROM news")["c"], 2)   # only 2 opened, 3 left pending
            p.scan(NOW); p.scan(NOW)
            self.assertEqual(db.one("SELECT COUNT(*) c FROM news")["c"], 5)
        finally:
            eng.OPEN_BUDGET = old


class BarAndLiquidity(unittest.TestCase):
    def test_bar_is_030_and_stored_with_trade(self):
        p, db, b, _ = make(HOT)
        self.assertEqual(p.conditions()["min_signal_score"], 0.30)
        p.scan(NOW); p.enter(NOW)
        t = db.one("SELECT * FROM trades")
        self.assertEqual(t["min_score"], 0.30)
        self.assertGreaterEqual(t["catalyst_score"], 0.30)
        self.assertIn("passed", t["liquidity_note"])
        self.assertIn("Catalyst score", t["reason"])

    def test_email_cannot_change_the_bar(self):
        p, db, b, _ = make(HOT)
        directives.record(db, "m", "x", {"min_signal_score": 0.05}, [])
        self.assertEqual(p.conditions()["min_signal_score"], 0.30)
        ch, _ = directives.parse("Set the minimum signal score to 5%.")
        self.assertNotIn("min_signal_score", ch)

    def test_illiquid_name_excluded_and_reason_recorded(self):
        p, db, b, _ = make(HOT)
        b.adv["AAA"] = 400_000.0                       # far below the $10M floor
        p.scan(NOW); p.enter(NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 0)
        ex = db.one("SELECT exclusion FROM news WHERE symbol='AAA'")["exclusion"]
        self.assertIn("average dollar volume", ex)
        self.assertIn("below", ex)

    def test_order_too_large_for_volume_and_otc_and_cheap(self):
        from anchorline import liquidity
        good = {"exchange": "NASDAQ"}
        liq = {"avg_dollar_volume": 12_000_000, "days": 20, "feed": "sip"}
        self.assertTrue(liquidity.check(good, 50.0, liq, 7000)[0])
        ok, note = liquidity.check(good, 50.0, liq, 90_000)
        self.assertFalse(ok); self.assertIn("% of average daily", note)
        ok, note = liquidity.check({"exchange": "OTC"}, 50.0, liq, 1000)
        self.assertFalse(ok); self.assertIn("OTC", note)
        ok, note = liquidity.check(good, 2.0, liq, 1000)
        self.assertFalse(ok); self.assertIn("minimum", note)
        ok, note = liquidity.check(good, 50.0, {"avg_dollar_volume": None, "days": 0, "feed": None}, 1000)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
