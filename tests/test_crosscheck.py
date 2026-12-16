"""The cross-check: five or more independent source families are asked, weighed, and only then is an order placed."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from anchorline import config, consensus, sources
from tests.test_pilot import HOT, NOW, make

SILENT = {"yahoo": [], "gnews": [], "sa": [], "sec": []}
T = "AAA raises full-year guidance and reports record revenue"


def trades(db):
    return db.one("SELECT COUNT(*) c FROM trades")["c"]


class CrossCheck(unittest.TestCase):
    def test_a_single_source_is_not_enough(self):
        p, db, b, _ = make(HOT, cx=SILENT)
        p.scan(NOW); p.enter(NOW)
        self.assertEqual(trades(db), 0)
        n = db.one("SELECT * FROM news")
        self.assertEqual(n["acted"], 0)                      # waits, can still qualify later
        self.assertIn("rule: cross_check", n["exclusion"])
        self.assertEqual(n["cx_state"], "wait")
        self.assertLess(n["cx_agree"], consensus.MIN_AGREEMENT)

    def test_waits_then_trades_when_other_sources_catch_up(self):
        p, db, b, http = make(HOT, cx=SILENT)
        p.scan(NOW); p.enter(NOW)
        self.assertEqual(trades(db), 0)
        http.cx = {}                                          # Yahoo, Google News, Seeking Alpha, SEC now agree
        p.enter(NOW)                                          # inside the recheck window: no new look yet
        self.assertEqual(trades(db), 0)
        later = NOW + consensus.RECHECK + timedelta(minutes=1)
        p.enter(later)
        self.assertEqual(trades(db), 1)

    def test_six_families_are_weighed_and_written_into_the_reason(self):
        p, db, b, _ = make(HOT)
        p.scan(NOW); p.enter(NOW); p.reconcile(NOW)
        t = db.one("SELECT * FROM trades")
        self.assertIn("6 of 6 source families answered", t["reason"])
        for name in ("SEC EDGAR filings", "Yahoo Finance", "Reuters, AP, Bloomberg", "Seeking Alpha"):
            self.assertIn(name, t["reason"])
        self.assertIn("https://finance.example/y1", t["reason"])
        self.assertIn("https://news.example/g1", t["reason"])
        self.assertIn("link not shown", t["reason"])          # Seeking Alpha is paywalled: counted, never linked
        self.assertEqual(db.one("SELECT COUNT(*) c FROM evidence WHERE news_id=?", (t["news_id"],))["c"], 6)

    def test_fewer_than_five_answering_waits(self):
        p, db, b, _ = make(HOT, cx={"sa": None, "sec": None})
        p.scan(NOW); p.enter(NOW)
        n = db.one("SELECT * FROM news")
        self.assertEqual((trades(db), n["cx_state"]), (0, "wait"))
        self.assertIn("4 of 6", n["cx_note"])

    def test_one_down_family_does_not_stop_a_well_supported_trade(self):
        p, db, b, _ = make(HOT, cx={"sa": None})              # five of six answer, the rest agree
        p.scan(NOW); p.enter(NOW)
        self.assertEqual(trades(db), 1)

    def test_a_negative_filing_vetoes_for_good(self):
        p, db, b, http = make(HOT)
        http.cx = {"sec": [("8-K - Current report", "https://www.sec.gov/x-index.htm")]}
        orig = http._cx

        def bad_sec(url):
            r = orig(url)
            if r and "browse-edgar" in url:
                return 200, url, "application/xml", r[3].replace("Item 2.02: Results of Operations", "Item 4.02: Non-reliance")
            return r
        http._cx = bad_sec
        p.scan(NOW); p.enter(NOW)
        n = db.one("SELECT * FROM news")
        self.assertEqual((trades(db), n["acted"], n["cx_state"]), (0, -1, "veto"))
        self.assertIn("cross_check", n["exclusion"])

    def test_major_outlet_contradiction_vetoes(self):
        bad = [("Alpha Corp (AAA) misses estimates and cuts guidance - Reuters", "https://news.example/bad")]
        p, db, b, _ = make(HOT, cx={"gnews": bad})
        p.scan(NOW); p.enter(NOW)
        n = db.one("SELECT * FROM news")
        self.assertEqual((trades(db), n["cx_state"]), (0, "veto"))
        self.assertIn("contradict: Reuters, AP, Bloomberg", n["cx_note"])

    def test_bar_is_untouched_and_cross_check_cannot_admit_a_weak_signal(self):
        self.assertEqual(config.DEFAULT_CONDITIONS["min_signal_score"], 0.30)
        weak = [("Alpha Corp (NASDAQ: AAA) launches new widget", "https://example.com/w", "Wed, 16 Dec 2026 14:00:00 +0000")]
        p, db, b, _ = make(weak)
        p.scan(NOW); p.enter(NOW)
        self.assertEqual(trades(db), 0)                        # unanimous corroboration cannot rescue a sub-bar score

    def test_closed_trade_teaches_the_families_that_confirmed(self):
        p, db, b, _ = make(HOT)
        p.scan(NOW); p.enter(NOW); p.reconcile(NOW)
        before = {r["id"]: sources.trust_of(r) for r in db.q("SELECT * FROM sources WHERE kind='cx'")}
        b.prices["AAA"] = 48.0                                 # -4%: the confirming families led the system wrong
        p.exits(NOW); p.reconcile(NOW)
        after = {r["id"]: sources.trust_of(r) for r in db.q("SELECT * FROM sources WHERE kind='cx'")}
        for fid in ("cx_yahoo", "cx_gnews", "cx_major", "cx_sec"):
            self.assertLess(after[fid], before[fid], fid)

    def test_cross_check_families_are_never_probed_as_feeds(self):
        p, db, b, _ = make(HOT)
        p.scan(NOW)
        self.assertEqual(db.one("SELECT status FROM sources WHERE id='cx_yahoo'")["status"], "followed")


if __name__ == "__main__":
    unittest.main()


class Acquirer(unittest.TestCase):
    def test_buyer_is_not_scored_as_a_takeover_target(self):
        from anchorline.signals import score_text
        self.assertEqual(score_text("AppLovin to acquire Criteo for $1.5B in all-cash deal")[1], [])
        self.assertEqual(score_text("AppLovin makes $1.5B all-cash offer for Criteo")[1], [])
        self.assertIn("takeover target (+0.65)",
                      score_text("Criteo to be acquired by AppLovin in all-cash transaction")[1])
