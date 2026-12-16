"""Cash-only sizing, state that survives a restart, and a tick that is safe to repeat."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anchorline import __main__ as cli, config, export, scheduler, store
from anchorline.broker import FakeBroker
from anchorline.engine import Pilot, cash_guard, size_entry
from tests.test_pilot import HOT, NOW, make

UTC = timezone.utc
COND = config.DEFAULT_CONDITIONS


class CashOnly(unittest.TestCase):
    def test_buying_power_is_never_an_input(self):
        # Paper account: cash 100,000 but buying power 200,000. Sizing takes settled cash only.
        b = FakeBroker(equity=100000.0, prices={"AAA": 50.0})
        a = b.account()
        self.assertEqual(a["buying_power"], 200000.0)
        self.assertEqual(size_entry(a["equity"], a["settled_cash"], 0, 0, COND), 7000.0)
        # With little cash left the order is cut to the cash above the floor, however large buying power is.
        self.assertEqual(size_entry(100000, 8000, 0, 0, COND), 3000.0)
        self.assertEqual(size_entry(100000, 5000, 0, 0, COND), 0.0)
        self.assertEqual(size_entry(100000, -4000, 0, 0, COND), 0.0)      # negative cash = margin already used

    def test_order_that_breaches_floor_is_refused(self):
        ok, why = cash_guard(100000, 9000, 0, 6000, COND)               # leaves 3,000 < 5,000 floor
        self.assertFalse(ok)
        self.assertIn("below the floor", why)
        self.assertTrue(cash_guard(100000, 9000, 0, 4000, COND)[0])
        self.assertFalse(cash_guard(100000, 9000, 3000, 2000, COND)[0])  # counts orders still pending
        self.assertFalse(cash_guard(100000, 0, 0, 100, COND)[0])

    def test_engine_never_spends_margin_even_if_the_broker_would_allow_it(self):
        for cash in (4000.0, 5200.0):       # below the floor already / just above it
            p, db, b, _ = make(HOT, prices={"AAA": 50.0, "ZZZ": 95.0})
            b.allow_margin = True           # a broker that would happily lend: the engine must stop first
            b.cash = cash
            b.pos = {"ZZZ": {"qty": 1000.0, "avg": 95.0}}           # 95,000 invested, so equity is ~100k
            floor = 0.05 * b.account()["equity"]
            p.scan(NOW); p.enter(NOW); p.reconcile(NOW)
            self.assertGreaterEqual(b.cash, min(cash, floor) - 0.01, f"cash fell below floor with {cash}")
            self.assertGreater(b.cash, 0)
            if cash < floor:
                self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 0)

    def test_cash_never_goes_below_floor_across_many_buys(self):
        items = [(f"Co{i} Corp (NASDAQ: S{i}) raises full-year guidance and reports record revenue",
                  f"https://example.com/{i}", "Wed, 16 Dec 2026 14:00:00 +0000") for i in range(12)]
        p, db, b, _ = make(items, prices={f"S{i}": 20.0 for i in range(12)})
        from anchorline.signals import TickerResolver
        p.resolver = TickerResolver(data={str(i): {"cik_str": i, "ticker": f"S{i}", "title": f"Co{i} Corp"}
                                          for i in range(12)})
        p.scan(NOW); p.enter(NOW)
        eq = b.account()["equity"]
        self.assertGreaterEqual(b.cash, 0.05 * eq - 0.01)
        self.assertGreaterEqual(b.cash, 0)


class Persistence(unittest.TestCase):
    def test_state_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            p, db, b, _ = make(HOT)
            p.scan(NOW); p.enter(NOW); p.reconcile(NOW)
            store.save(db, d)
            db2 = store.load(d)             # a brand new process: nothing in memory
            self.assertEqual(db2.one("SELECT symbol FROM trades")["symbol"], "AAA")
            self.assertEqual(db2.one("SELECT COUNT(*) c FROM news")["c"], db.one("SELECT COUNT(*) c FROM news")["c"])

    def test_state_json_is_public_safe(self):
        with tempfile.TemporaryDirectory() as d:
            p, db, b, _ = make(HOT)
            db.x("INSERT INTO emails(message_id,direction,from_addr,subject,body,at,trusted,handled) "
                 "VALUES('m1','in','someone.else@example.org','hello','private words','2026-12-16',0,'ignored')")
            store.save(db, d)
            export.write(db, d)
            raw = open(os.path.join(d, "state.json")).read() + open(os.path.join(d, "state.sql")).read()
            self.assertNotIn("private words", raw)
            self.assertNotIn("someone.else@example.org", raw)
            for k in ("karthik", "family", "anand"):
                self.assertIn(k, json.loads(open(os.path.join(d, "state.json")).read()))


class Tick(unittest.TestCase):
    def test_repeated_ticks_do_not_double_trade_or_double_report(self):
        p, db, b, _ = make(HOT)
        for _ in range(4):
            scheduler.tick(p, NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 1)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM reports")["c"], 1)
        self.assertEqual(len(p.mail.sent), 1) if hasattr(p.mail, "sent") else None

    def test_tick_after_restart_continues_without_repeating(self):
        with tempfile.TemporaryDirectory() as d:
            p, db, b, _ = make(HOT)
            scheduler.tick(p, NOW); store.save(db, d)
            db2 = store.load(d)
            p2 = Pilot(db2, b, p.http, p.mail, p.resolver)
            scheduler.tick(p2, NOW)
            self.assertEqual(db2.one("SELECT COUNT(*) c FROM trades")["c"], 1)
            self.assertEqual(db2.one("SELECT COUNT(*) c FROM reports")["c"], 1)

    def test_missing_secrets_are_named_not_valued(self):
        saved = {k: os.environ.pop(k, None) for k in cli.REQUIRED}
        try:
            self.assertEqual(cli.missing_config(), ["ALPACA_KEY_ID", "ALPACA_SECRET_KEY"])
            self.assertEqual(cli.tick(NOW), 2)
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v


class NoMail(unittest.TestCase):
    def test_trading_continues_without_a_mailbox(self):
        from anchorline.mailer import NoMailbox
        p, db, b, _ = make(HOT)
        p.mail = NoMailbox()
        scheduler.tick(p, NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 1)      # still scanned and traded
        self.assertEqual(db.one("SELECT COUNT(*) c FROM reports")["c"], 0)     # report skipped
        self.assertEqual(db.one("SELECT COUNT(*) c FROM runs WHERE ok=0")["c"], 0)   # and nothing counted as a failure

    def test_mailbox_arriving_later_needs_no_code_change(self):
        from anchorline.mailer import FakeMailbox, NoMailbox
        p, db, b, _ = make(HOT)
        p.mail = NoMailbox(); scheduler.tick(p, NOW)
        p.mail = FakeMailbox(); scheduler.tick(p, NOW)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM reports")["c"], 1)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 1)


class StateWithoutMail(unittest.TestCase):
    def test_tick_without_mailbox_still_writes_state_json_with_the_trade(self):
        from anchorline.mailer import NoMailbox
        p, db, b, http = make(HOT)
        with tempfile.TemporaryDirectory() as d:
            os.environ["ANCHORLINE_STATE_DIR"] = d
            try:
                code = cli.run(b, NoMailbox(), http, NOW, p.resolver)
            finally:
                os.environ.pop("ANCHORLINE_STATE_DIR", None)
            self.assertEqual(code, 0)
            state = json.load(open(os.path.join(d, "state.json")))
            self.assertEqual([t["symbol"] for t in state["karthik"]["trades"]], ["AAA"])
            self.assertTrue(os.path.getsize(os.path.join(d, "state.sql")) > 0)
            self.assertEqual(state["karthik"]["reports"], [])        # no report, and nothing broke


class FamilyView(unittest.TestCase):
    def test_exact_equal_share_with_cents_and_nothing_about_other_families(self):
        db = store.load(tempfile.mkdtemp())
        f = export.family(db)
        self.assertAlmostEqual(f["share_pct"], 100 / 14, places=9)
        self.assertEqual(round(f["value"], 2), 7142.86)
        self.assertEqual(round(f["start_value"], 2), 7142.86)
        self.assertEqual(sorted(f), ["cash", "completed", "curve", "family", "gain", "open", "return_pct",
                                     "share_pct", "start_value", "value"])      # no count, no names, no totals of others

    def test_anand_view_is_a_summary_not_a_trade_list(self):
        p, db, b, _ = make(HOT)
        a = export.anand(db)
        self.assertEqual(sorted(a), ["curve", "recent", "stats"])
        self.assertLessEqual(len(a["recent"]), 5)


if __name__ == "__main__":
    unittest.main()
