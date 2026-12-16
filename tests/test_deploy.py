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
            gens = {json.loads(open(os.path.join(d, f)).read())["generated_at"]
                    for f in ("state.json", "state.family.json", "state.anand.json")}
            self.assertEqual(len(gens), 1)                       # all three written from one build, one timestamp
            for k, f in (("karthik", "state.json"), ("family", "state.family.json"), ("anand", "state.anand.json")):
                doc = json.loads(open(os.path.join(d, f)).read())
                self.assertIn(k, doc)
                self.assertEqual({x for x in doc if x in ("karthik", "family", "anand")}, {k})   # only its own view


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


class AuditFixes(unittest.TestCase):
    def test_email_decimals_negation_and_floor(self):
        from anchorline import directives as D
        self.assertEqual(D.parse("Max 2.5% per position.")[0], {"max_position_pct": 2.5})
        self.assertEqual(D.parse("Keep at least 7.5% cash.")[0], {"cash_floor_pct": 7.5})
        self.assertEqual(D.parse("Do not pause trading.")[0], {})
        ch = D.parse("Stop trading in TSLA and avoid NVDA.")[0]
        self.assertNotIn("trading_enabled", ch)
        self.assertEqual(sorted(ch["blocked_symbols_add"]), ["NVDA", "TSLA"])
        self.assertEqual(D.parse("Max 3% per position, size each trade 2%.")[0],
                         {"max_position_pct": 3.0, "target_position_pct": 2.0})
        self.assertEqual(D.parse("Pause trading.")[0], {"trading_enabled": False})
        cond = D.apply_limits({**config.DEFAULT_CONDITIONS, "cash_floor_pct": 0.0})
        self.assertGreaterEqual(cond["cash_floor_pct"], config.MIN_CASH_FLOOR_PCT)

    def test_stranger_address_is_not_echoed(self):
        from anchorline import directives as D
        ok, why = D.sender_is_karthik("Mallory <mallory@evil.example>")
        self.assertFalse(ok)
        self.assertNotIn("mallory", why)

    def test_hold_limit_exit_from_midday_on_day_three(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, NOW)
        t = db.one("SELECT * FROM trades")
        db.x("UPDATE trades SET entry_date='2026-12-14' WHERE id=?", (t["id"],))   # Mon entry; Thu = day 3
        thu_noon = datetime(2026, 12, 17, 17, 30, tzinfo=timezone.utc)             # 12:30 ET
        p.exits(thu_noon)
        self.assertIn("hold limit", db.one("SELECT exit_reason FROM trades")["exit_reason"] or "")

    def test_crash_between_row_and_order_is_recovered(self):
        p, db, b, _ = make(HOT)
        real = b.buy_notional
        def boom(*a, **k): raise RuntimeError("runner died")
        b.buy_notional = boom
        with self.assertRaises(RuntimeError):
            p.scan(NOW); p.enter(NOW)
        self.assertEqual(db.one("SELECT status FROM trades")["status"], "pending_entry")
        p.reconcile(NOW)                      # the order never left: row is cancelled, nothing orphaned
        self.assertEqual(db.one("SELECT status FROM trades")["status"], "cancelled")
        self.assertEqual(b.positions(), {})
        b.buy_notional = real

    def test_exit_already_sent_is_adopted_not_doubled(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, NOW)
        t = db.one("SELECT * FROM trades")
        b.sell_qty(t["symbol"], t["entry_qty"], f"anch-x-{t['id']}")               # exit sent, never recorded
        p.exits(datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc))
        self.assertEqual(db.one("SELECT status FROM trades")["status"], "pending_exit")
        p.reconcile(NOW)
        self.assertEqual(db.one("SELECT status FROM trades")["status"], "completed")


class Serverless(unittest.TestCase):
    def _run(self, blob, broker=None, mail=None, now=NOW, **kw):
        from anchorline import serverless as sv
        from anchorline.mailer import FakeMailbox
        p, db, b, _ = make(HOT)
        return sv.run_tick(blob, broker or b, mail or FakeMailbox(), lambda bud: p.http, now,
                           resolver=p.resolver, **kw), b

    def test_state_round_trips_through_blob_and_second_call_does_not_repeat(self):
        from anchorline.blobstore import MemBlob
        blob = MemBlob(clock=lambda: NOW)
        (code, summ), b = self._run(blob)
        self.assertEqual(code, 200, summ)
        self.assertIn("state/state.sql", blob.files)
        db = store.from_text(blob.files["state/state.sql"][0].decode())
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 1)
        (code2, _), _ = self._run(blob, broker=b)               # same broker (same account), later call
        self.assertEqual(code2, 200)
        db = store.from_text(blob.files["state/state.sql"][0].decode())
        self.assertEqual(db.one("SELECT COUNT(*) c FROM trades")["c"], 1)         # no double trade
        self.assertEqual(db.one("SELECT COUNT(*) c FROM reports")["c"], 1)        # no double report

    def test_published_files_are_one_per_view_and_in_blob(self):
        from anchorline.blobstore import MemBlob
        blob = MemBlob(clock=lambda: NOW); self._run(blob)
        for path, own in (("export/state.json", "karthik"), ("export/state.family.json", "family"),
                          ("export/state.anand.json", "anand")):
            doc = json.loads(blob.files[path][0])
            self.assertEqual({k for k in doc if k in ("karthik", "family", "anand")}, {own})

    def test_two_calls_at_once_only_one_runs(self):
        from anchorline import lock
        from anchorline.blobstore import MemBlob
        blob = MemBlob(clock=lambda: NOW)
        h = lock.acquire(blob, "first", NOW)
        self.assertIsNotNone(h)
        (code, summ), _ = self._run(blob)                       # lock held: the second caller must do nothing
        self.assertEqual((code, summ["status"]), (409, "busy"))
        self.assertNotIn("state/state.sql", blob.files)
        lock.release(blob, h)
        (code, _), _ = self._run(blob)
        self.assertEqual(code, 200)
        self.assertNotIn("lock/tick.json", blob.files)           # released after the run

    def test_expired_lock_is_taken_over_by_exactly_one(self):
        from datetime import timedelta
        from anchorline import lock
        from anchorline.blobstore import MemBlob
        blob = MemBlob(clock=lambda: NOW - timedelta(seconds=300))
        lock.acquire(blob, "dead", NOW - timedelta(seconds=300))
        blob.clock = lambda: NOW
        a = lock.acquire(blob, "a", NOW)
        b2 = lock.acquire(blob, "b", NOW)
        self.assertIsNotNone(a); self.assertIsNone(b2)

    def test_bad_alpaca_key_stops_before_any_job_and_releases_lock(self):
        from anchorline.blobstore import MemBlob
        from anchorline.broker import BrokerError
        blob = MemBlob(clock=lambda: NOW)
        p, db, b, _ = make(HOT)
        def boom(): raise BrokerError("GET /v2/account -> 401")
        b.account = boom
        (code, summ), _ = self._run(blob, broker=b)
        self.assertEqual((code, summ["status"]), (502, "alpaca_auth_or_connection_failed"))
        self.assertNotIn("lock/tick.json", blob.files)

    def test_token_check(self):
        from anchorline import serverless as sv
        self.assertTrue(sv.token_ok("s3cret", "s3cret"))
        self.assertFalse(sv.token_ok("", "s3cret"))
        self.assertFalse(sv.token_ok("s3cret", ""))      # an unset token matches nothing
        self.assertFalse(sv.token_ok("nope", "s3cret"))

    def test_out_of_time_never_records_a_bad_link_or_dropped_source(self):
        from anchorline.budget import Budget
        from anchorline.net import Http
        h = Http(Budget(-1))                               # already out of time
        self.assertEqual(h.get("https://example.com")[3], "time budget used up")
        p, db, b, _ = make(HOT)
        p.http = h
        p.resolver = p.resolver or None
        from anchorline import sources
        before = db.q("SELECT id,status FROM sources ORDER BY id")
        sources.refresh(db, h, p.resolver)
        self.assertEqual(db.q("SELECT id,status FROM sources ORDER BY id"), before)

    def test_blob_call_url_and_headers_match_the_official_client(self):
        from anchorline import blobstore as bs
        seen = {}
        class R:
            status = 200
            headers = {}
            def read(self, *a): return b'{"url":"https://s.public.blob.vercel-storage.com/x","etag":"e1","pathname":"x"}'
            def __enter__(self): return self
            def __exit__(self, *a): pass
        import urllib.request as ur
        real = ur.urlopen
        def fake(req, **kw): seen["req"] = req; return R()
        ur.urlopen = fake
        try:
            b = bs.Blob(token="vercel_blob_rw_STORE123_secretpart", access="public")
            b.put("export/a.json", "{}", "application/json", overwrite=True)
        finally:
            ur.urlopen = real
        r = seen["req"]
        self.assertTrue(r.full_url.startswith("https://vercel.com/api/blob/?pathname=export%2Fa.json"))
        h = {k.lower(): v for k, v in r.header_items()}
        self.assertEqual(h["x-allow-overwrite"], "1"); self.assertEqual(h["x-vercel-blob-access"], "public")
        self.assertEqual(h["x-api-version"], "13"); self.assertEqual(r.get_method(), "PUT")
        self.assertEqual(b.public_base(), "https://STORE123.public.blob.vercel-storage.com")
        self.assertNotIn("secretpart", repr(b))


class Review(unittest.TestCase):
    def test_mail_password_whitespace_is_stripped_in_one_place(self):
        saved = {k: os.environ.get(k) for k in ("MAIL_PASSWORD", "MAIL_ADDRESS")}
        try:
            os.environ["MAIL_PASSWORD"] = " abcd efgh\tijkl mnop \n"
            os.environ["MAIL_ADDRESS"] = " squad_1@pg27.mesaschool.co "
            s = config.mail_settings()
            self.assertEqual(s["password"], "abcdefghijklmnop")
            self.assertEqual(s["address"], "squad_1@pg27.mesaschool.co")
            os.environ["MAIL_PASSWORD"] = "   "
            self.assertIsNone(config.mail_settings()["password"])        # blank counts as not set: no mailbox
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_daily_bars_request_carries_a_start_date_and_failures_are_named(self):
        from anchorline.broker import AlpacaPaper, BrokerError
        from anchorline import liquidity
        b = AlpacaPaper(key_id="k", secret="s")
        urls = []
        def fake(method, url, body=None):
            urls.append(url); raise BrokerError("GET bars -> 403: forbidden")
        b._req = fake
        liq = b.liquidity("AAPL")
        self.assertTrue(all("&start=20" in u for u in urls) and len(urls) == 2)     # sip then iex, both dated
        self.assertIsNone(liq["avg_dollar_volume"])
        ok, note = liquidity.check({"exchange": "NASDAQ"}, 100.0, liq, 5000)
        self.assertFalse(ok)
        self.assertIn("data call failed", note)


class ReportTo(unittest.TestCase):
    def test_recipient_comes_from_the_environment_and_falls_back_to_the_squad_address(self):
        saved = os.environ.get("REPORT_TO")
        try:
            os.environ.pop("REPORT_TO", None)
            self.assertEqual(config.report_to(), config.CONTACT)
            os.environ["REPORT_TO"] = " someone@example.org "
            self.assertEqual(config.report_to(), "someone@example.org")
            os.environ["REPORT_TO"] = "not an address"
            self.assertEqual(config.report_to(), config.CONTACT)         # junk never redirects the report
            os.environ["REPORT_TO"] = ""
            self.assertEqual(config.report_to(), config.CONTACT)         # blank secret = unset
        finally:
            os.environ.pop("REPORT_TO", None) if saved is None else os.environ.__setitem__("REPORT_TO", saved)

    def test_report_is_sent_to_report_to(self):
        os.environ["REPORT_TO"] = "tester@example.org"
        try:
            p, db, b, _ = make(HOT)
            scheduler.tick(p, NOW)
            self.assertEqual(p.mail.outbox[0]["to"], "tester@example.org")
        finally:
            os.environ.pop("REPORT_TO", None)
