"""The pilot: scan news, enter on catalysts, exit on rules, learn, reconcile with the broker."""
import json
import time as _time
from concurrent.futures import ThreadPoolExecutor
import uuid
from datetime import datetime, time, timedelta, timezone

from . import calendar_us as cal
from . import config, consensus, directives, liquidity, net, sources
from .budget import OutOfTime
from .db import now_iso
from .signals import TickerResolver, assess, assess_body, sec_doc_url, worth_opening

MAX_ITEM_AGE = timedelta(hours=24)
OPEN_PER_CALL = 24       # per serverless call; the rest carries over to the next call
OPEN_WORKERS = 8
ENTRY_MIN_LEFT = 9.0       # seconds a call must still have to verify a link, size and place one order
OPEN_BUDGET = 90         # article bodies opened per scan (keeps runs short and polite to SEC)


def size_entry(equity, settled_cash, held_value, pending_buys, cond):
    """Size from SETTLED CASH and the cash floor first, then the position cap, then the target size.
    Buying power is never an input: the paper account reports 2x cash as margin, and margin must not be used."""
    if settled_cash <= 0:
        return 0.0                      # negative cash would mean margin is already in use: buy nothing
    cap = cond["max_position_pct"] / 100 * equity - held_value
    target = cond["target_position_pct"] / 100 * equity
    floor = cond["cash_floor_pct"] / 100 * equity
    available = settled_cash - pending_buys - floor
    n = min(target, cap, available)
    return round(n, 2) if n >= 25 else 0.0


def cash_guard(equity, settled_cash, pending_buys, notional, cond):
    """Last check before any buy order: it must leave settled cash at or above the floor. Returns (ok, why)."""
    floor = cond["cash_floor_pct"] / 100 * equity
    if settled_cash <= 0:
        return False, f"settled cash ${settled_cash:,.2f} is not positive (margin would be in use)"
    after = settled_cash - pending_buys - notional
    if after < floor - 0.005:
        return False, (f"order ${notional:,.2f} would leave settled cash ${after:,.2f}, below the floor "
                       f"${floor:,.2f} ({cond['cash_floor_pct']}% of equity)")
    return True, f"settled cash after order ${after:,.2f} >= floor ${floor:,.2f}"


class Pilot:
    def __init__(self, db, broker, http, mailbox, resolver=None, budget=None, panel=None):
        self.db, self.broker, self.http, self.mail = db, broker, http, mailbox
        self.resolver = resolver
        self.panel = panel           # consensus.Panel; built on first use (it needs the ticker list)
        self.budget = budget         # optional budget.Budget (serverless call); None = unbounded (tests, local runs)
        self.checkpoint = None       # optional callable: persist state (set by `tick`). Called with urgent=True just
                                     # before an order leaves, so a killed call can never orphan a position.
        sources.seed(db)
        consensus.seed(db)

    def _panel(self):
        if self.panel is None:
            if self.resolver is None:
                self.resolver = TickerResolver(self.http)
            self.panel = consensus.Panel(self.http, self.resolver)
        return self.panel

    # ---------- helpers ----------
    def left(self):
        """Seconds left in this call (infinite when unbounded)."""
        return float("inf") if self.budget is None else self.budget.left()

    def conditions(self):
        return directives.effective_conditions(self.db)

    def in_window(self, day):
        return config.WINDOW_START <= day.isoformat() <= config.WINDOW_END

    def run_job(self, name, day, fn):
        """Run fn and write a real run record (duration, API calls, cost) for the cost view."""
        started = datetime.now(timezone.utc)
        t0, calls0 = _time.perf_counter(), self.broker.calls + self.http.calls
        ok, note = 1, ""
        try:
            r = fn()
            note = str(r)[:300] if r is not None else ""
        except Exception as e:  # noqa: BLE001 - a failed job must not kill the scheduler
            ok, note = 0, f"{type(e).__name__}: {e}"[:300]
        dur = _time.perf_counter() - t0
        calls = self.broker.calls + self.http.calls - calls0
        cost = dur * config.COST["compute_usd_per_second"]
        self.db.x("INSERT INTO runs(job,day,started_at,ended_at,duration_s,api_calls,llm_tokens,cost_usd,ok,note) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (name, day.isoformat(), started.isoformat(timespec="seconds"), now_iso(),
                   round(dur, 3), calls, 0, cost, ok, note))
        if self.checkpoint:
            self.checkpoint(urgent=False)
        return ok

    # ---------- mail in ----------
    def poll_mail(self):
        state = self.db.kv_get("imap_state", {})
        msgs, state = self.mail.fetch_new(state)
        n_dir, n_spam = 0, 0
        for m in msgs:
            if self.db.one("SELECT 1 x FROM emails WHERE message_id=?", (m["message_id"],)):
                continue
            folder = m.get("folder", "INBOX")
            ok, why = directives.sender_is_karthik(m["from"], m.get("auth", ""))
            handled = f"ignored: {why}"
            if folder == "SPAM":
                n_spam += 1
            if ok:
                changes, notes = directives.parse(m["body"])
                before = self.conditions()
                directives.record(self.db, m["message_id"], m["body"], changes, notes)
                handled = f"directive applied: {json.dumps(changes)}" + (f"; not understood: {notes}" if notes else "")
                if folder == "SPAM":
                    handled += "; FOUND IN THE SPAM FOLDER (exact sender matched), applied anyway"
                n_dir += 1
                self._ack(m, changes, notes, before)
            elif folder == "SPAM":
                handled += " (in spam folder)"
            self.db.x("INSERT INTO emails(message_id,direction,from_addr,to_addr,subject,body,at,trusted,handled,folder) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (m["message_id"], "in", m["from"], m.get("to", ""), m["subject"], m["body"],
                       now_iso(), int(ok), handled, folder))
        self.db.kv_set("imap_state", state)
        note = f"{len(msgs)} new mail, {n_dir} directive(s)"
        if n_spam:
            note += f", {n_spam} found in SPAM folder"
        return note

    def _ack(self, m, changes, notes, before):
        after = self.conditions()
        lines = []
        if m.get("folder") == "SPAM":
            lines += ["NOTE: your email was in my spam folder, not the inbox. It was accepted because the sender address "
                      "matched exactly. Please mark it 'not spam' so later changes arrive normally.", ""]
        if changes:
            lines += ["Got it. Here is what changed:"] + [f"  - {x}" for x in directives.explain(changes, before, after)]
            lines += ["", "It takes effect at the next scan (about every 15 minutes while the market is open)."]
        else:
            lines += ["I did not find a rule to change in this email, so nothing changed."]
        if notes:
            lines += ["", "I could not turn these into a rule and did NOT act on them:"] + [f"  - {n}" for n in notes]
        if notes or not changes:
            lines += ["", "Wording that works, for example: " + "; ".join(f"'{x}'" for x in directives.EXAMPLES) + "."]
        lines += ["", "Rules now in force:"] + [f"  - {x}" for x in directives.rules_in_force(after)]
        self.mail.send(config.report_to(), "Re: " + (m["subject"] or "pilot conditions"), "\n".join(lines),
                       in_reply_to=m["message_id"])

    # ---------- scan ----------
    def scan(self, now):
        if self.resolver is None:
            self.resolver = TickerResolver(self.http)
            if not self.resolver.by_cik:
                raise RuntimeError("SEC ticker list unavailable (or out of time): scan skipped, nothing recorded")
        followed = sources.refresh(self.db, self.http, self.resolver, now.astimezone(timezone.utc))
        new = 0
        # Which pages need opening is decided first, then they are fetched side by side; what exceeds the per-call
        # cap is simply not looked at yet (never recorded as "no signal") and is picked up by the next call.
        cap = OPEN_BUDGET if self.budget is None else min(OPEN_BUDGET, OPEN_PER_CALL)
        wanted = []
        for sid, (src, items) in followed.items():
            trust = sources.trust_of(self.db.one("SELECT * FROM sources WHERE id=?", (sid,)))
            for it in sorted(items, key=lambda i: i["published"] or now, reverse=True):
                pub = it["published"]
                if not pub or pub > now or now - pub > MAX_ITEM_AGE:
                    continue
                if self.db.one("SELECT 1 x FROM news WHERE id=?", (sources.item_id(it["url"]),)):
                    continue
                a = assess(src["kind"], it, self.resolver, trust)
                weak = (not a) or (src["kind"] == "sec" and abs(a["score"]) < 0.4)
                if weak and worth_opening(src["kind"], it) and len(wanted) < cap:
                    wanted.append((src["kind"], it))
        with ThreadPoolExecutor(max_workers=OPEN_WORKERS) as pool:
            bodies = {it["url"]: b for (_, it), b in zip(wanted, pool.map(lambda w: self._open(*w), wanted))}
        for sid, (src, items) in followed.items():
            trust = sources.trust_of(self.db.one("SELECT * FROM sources WHERE id=?", (sid,)))
            for it in sorted(items, key=lambda i: i["published"] or now, reverse=True):
                pub = it["published"]
                if not pub or pub > now or now - pub > MAX_ITEM_AGE:
                    continue
                nid = sources.item_id(it["url"])
                if self.db.one("SELECT 1 x FROM news WHERE id=?", (nid,)):
                    continue
                a = assess(src["kind"], it, self.resolver, trust)
                weak = (not a) or (src["kind"] == "sec" and abs(a["score"]) < 0.4)
                if weak and worth_opening(src["kind"], it):
                    if it["url"] not in bodies:
                        continue            # beyond this call's cap: leave it for the next call
                    body = bodies[it["url"]]
                    if body is None:
                        continue            # out of time before the page was tried: not a failure, try next call
                    if not body:
                        k = f"open_fail:{nid}"
                        tries = self.db.kv_get(k, 0) + 1
                        self.db.kv_set(k, tries)
                        if tries < 3:
                            continue        # the page did not load: retry on a later scan (up to 3 tries)
                    a = assess_body(src["kind"], it, self.resolver, trust, body) or a
                if not a:
                    # evaluated, nothing tradable: remember so it is never re-fetched
                    self.db.x("INSERT INTO news(id,source_id,title,url,published_at,direction,score,fetched_at) "
                              "VALUES(?,?,?,?,?,'none',0,?)",
                              (nid, sid, it["title"], it["url"], pub.isoformat(timespec="seconds"), now_iso()))
                    continue
                self.db.x("INSERT INTO news(id,source_id,title,url,published_at,symbol,score,direction,rationale,fetched_at) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (nid, sid, it["title"], it["url"], pub.isoformat(timespec="seconds"),
                           a["symbol"], a["score"], a["direction"], a["rationale"], now_iso()))
                new += 1
        return f"{len(followed)} sources followed, {new} new signals"

    def _open(self, kind, item):
        """Fetch the article (or, for SEC, the filing's main exhibit) to read ticker and tone."""
        status, final, _, html = self.http.get(item["url"], max_bytes=150_000)
        if status == 0 and html == net.BUDGET_MSG:
            return None                    # not tried (out of time): the caller must not count it as a failed page
        if status != 200:
            return ""
        if kind == "sec":
            doc = sec_doc_url(html, item["url"])
            if not doc:
                return ""
            status, _, _, html = self.http.get(doc, max_bytes=150_000)
            if status == 0 and html == net.BUDGET_MSG:
                return None
            return html if status == 200 else ""
        return html

    def _cross_check(self, n, now):
        """Ask the other source families about this catalyst (at most every few minutes per item)."""
        row = self.db.one("SELECT cx_state, cx_at FROM news WHERE id=?", (n["id"],))
        panel = self._panel()
        if row["cx_state"] in ("pass", "veto") and row["cx_at"]:
            old = self.db.q("SELECT * FROM evidence WHERE news_id=?", (n["id"],))
            if old:
                return {"state": row["cx_state"], "note": self.db.one("SELECT cx_note FROM news WHERE id=?",
                                                                      (n["id"],))["cx_note"],
                        "votes": None, "stored": True}
        if row["cx_state"] == "wait" and row["cx_at"]:
            try:
                if now.astimezone(timezone.utc) - datetime.fromisoformat(row["cx_at"]) < consensus.RECHECK:
                    return {"state": "wait", "note": self.db.one("SELECT cx_note FROM news WHERE id=?",
                                                                 (n["id"],))["cx_note"], "votes": None}
            except ValueError:
                pass
        res = panel.evaluate(self.db, n, now.astimezone(timezone.utc))
        if res["state"] == "pass":
            panel.verify_links(res["votes"], res["origin"])
        consensus.store(self.db, n["id"], res, now.astimezone(timezone.utc).isoformat())
        return res

    def _cx_text(self, n):
        """The written cross-check that goes into the trade's reason: who confirmed, with links that open."""
        rows = self.db.q("SELECT * FROM evidence WHERE news_id=? ORDER BY family", (n["id"],))
        note = self.db.one("SELECT cx_note FROM news WHERE id=?", (n["id"],))["cx_note"] or ""
        ev = []
        for r in rows:
            if r["stance"] > 0 and not r["origin"] and r["title"]:
                shown = r["url"] if r["link_ok"] else "(link not shown: does not open logged out)"
                nm = consensus.FAMILIES[r["family"]][0].split(" (")[0]
                ev.append(f"{nm} [{r['outlet']}]: \"{r['title'][:110]}\" ({r['published_at'][:16]}Z) {shown}")
        return "Cross-check: " + note + (" Corroboration: " + " | ".join(ev) if ev else "")

    def _check_link(self, n):
        if n["link_ok"] is not None:
            return bool(n["link_ok"])
        ok, note = net.verify_link(self.http, n["url"])
        if note == net.BUDGET_MSG:
            raise OutOfTime()               # not tried: never record it as a broken link
        self.db.x("UPDATE news SET link_ok=?,link_note=?,link_checked_at=? WHERE id=?",
                  (int(ok), note, now_iso(), n["id"]))
        return ok

    # ---------- state ----------
    def _held_symbols(self):
        rows = self.db.q("SELECT symbol FROM trades WHERE status IN ('pending_entry','open','pending_exit')")
        return {r["symbol"] for r in rows}

    def completed_count(self):
        return self.db.one("SELECT COUNT(*) c FROM trades WHERE status='completed'")["c"]

    # ---------- entries ----------
    def candidates(self, now, cond):
        rows = self.db.q("SELECT * FROM news WHERE direction='long' AND acted=0 AND score>=? "
                         "ORDER BY score DESC", (cond["min_signal_score"],))
        return [r for r in rows if r["published_at"] <= now.astimezone(timezone.utc).isoformat()]

    def enter(self, now):
        day = now.astimezone(cal.ET).date()
        cond = self.conditions()
        if not cond["trading_enabled"]:
            return "trading paused by directive"
        if not self.in_window(day) or not cal.in_session(now):
            return "outside window/session"
        close = cal.market_close_dt(day)
        last_entry = close - timedelta(minutes=105 if day.isoformat() == config.WINDOW_END else 45)
        if now >= last_entry:
            return "past last-entry time"
        pos = self.broker.positions()
        made_today = self.db.one("SELECT COUNT(*) c FROM trades WHERE entry_date=?", (day.isoformat(),))["c"]
        held, entered = self._held_symbols(), []
        for n in self.candidates(now, cond):
            if made_today + len(entered) >= cond["max_new_entries_per_day"]:
                break
            if self.left() < ENTRY_MIN_LEFT:
                break                       # not enough time to verify, size and place safely: next call continues
            sym = n["symbol"]
            if sym in held or sym in cond["blocked_symbols"]:
                continue
            try:
                cx = self._cross_check(n, now)
            except OutOfTime:
                break
            if cx["state"] != "pass":
                tag = "excluded [rule: cross_check]" if cx["state"] == "veto" else "not bought [rule: cross_check]"
                self.db.x("UPDATE news SET acted=?,exclusion=? WHERE id=?",
                          (-1 if cx["state"] == "veto" else 0, f"{tag}: {cx['note']}", n["id"]))
                continue
            try:
                link_ok = self._check_link(n)
            except OutOfTime:
                break
            if not link_ok:
                row = self.db.one("SELECT link_note FROM news WHERE id=?", (n["id"],))
                self.db.x("UPDATE news SET acted=-1,exclusion=? WHERE id=?",      # unusable evidence: never trade on it
                          (f"excluded [rule: link_opens_logged_out]: {row['link_note']}", n["id"]))
                continue
            a = self.broker.asset(sym)
            if not a or not a["tradable"] or not a["fractionable"]:
                why = "not found at the broker" if not a else (
                    "not tradable" if not a["tradable"] else "not fractionable (cannot buy a dollar amount)")
                self.db.x("UPDATE news SET acted=-1,exclusion=? WHERE id=?",
                          (f"excluded [rule: tradable_and_fractionable]: {sym} is {why}", n["id"]))
                continue
            held_val = pos.get(sym, {}).get("market_value", 0.0)
            self.reconcile(now)       # settle what already filled so cash and pending orders are not double counted
            acct = self.broker.account()          # fresh read for every order
            pending = self.db.one("SELECT COALESCE(SUM(entry_notional),0) s FROM trades "
                                  "WHERE status='pending_entry'")["s"]
            notional = size_entry(acct["equity"], acct["settled_cash"], held_val, pending, cond)
            if notional <= 0:
                break   # cash floor reached
            try:
                px = self.broker.last_price(sym)
                liq = self.broker.liquidity(sym)
            except Exception:  # noqa: BLE001 - no price/volume data means we cannot show liquidity
                continue
            ok, lnote = liquidity.check(a, px, liq, notional)
            if not ok:
                self.db.x("UPDATE news SET acted=-1,exclusion=? WHERE id=?", (lnote, n["id"]))
                continue
            reason = (f"News-driven entry. Catalyst score {n['score']:+.2f} (bar {cond['min_signal_score']:.2f}). "
                      f"{n['rationale']} Article: {n['title']} ({n['url']}), published "
                      f"{n['published_at']}, link verified: {n['link_note']}. {self._cx_text(n)} "
                      f"Liquidity {lnote}. Source: {n['source_id']}. "
                      f"Planned exit: within {cond['max_hold_trading_days']} trading days, stop -{cond['stop_loss_pct']}%, "
                      f"target +{cond['take_profit_pct']}%.")
            ok_cash, cash_note = cash_guard(acct["equity"], acct["settled_cash"], pending, notional, cond)
            if not ok_cash:
                self.db.x("UPDATE news SET exclusion=? WHERE id=?",    # left pending: may qualify once cash is free
                          (f"not bought [rule: cash_floor]: {cash_note}", n["id"]))
                break
            # Record the trade BEFORE the order leaves, under a client id derived from the news item. If the run dies
            # between the two, the next reconcile finds the order (or proves it never left) instead of orphaning it.
            cid = f"anch-n{n['id']}"
            self.db.x("INSERT INTO trades(symbol,source_id,news_id,reason,news_url,news_title,news_published_at,"
                      "entry_order_id,entry_submitted_at,entry_date,entry_notional,catalyst_score,min_score,"
                      "liquidity_note,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending_entry')",
                      (sym, n["source_id"], n["id"], reason, n["url"], n["title"], n["published_at"],
                       "cid:" + cid, now_iso(), day.isoformat(), notional, n["score"], cond["min_signal_score"], lnote))
            if self.checkpoint:
                self.checkpoint(urgent=True)
            oid = self.broker.buy_notional(sym, notional, cid)
            self.db.x("UPDATE trades SET entry_order_id=? WHERE news_id=? AND entry_order_id=?",
                      (oid, n["id"], "cid:" + cid))
            self.db.x("UPDATE news SET acted=1 WHERE id=?", (n["id"],))
            held.add(sym)
            entered.append(sym)
        return f"entered {entered}"

    # ---------- reconcile (broker is the source of truth) ----------
    def reconcile(self, now):
        changed = 0
        for t in self.db.q("SELECT * FROM trades WHERE status IN ('pending_entry','pending_exit')"):
            if t["status"] == "pending_entry":
                ref = t["entry_order_id"] or ""
                if ref.startswith("cid:"):
                    o = self.broker.order_by_client(ref[4:])
                    if o is None:           # the order never reached the broker: nothing was bought
                        self.db.x("UPDATE trades SET status='cancelled',exit_reason=? WHERE id=?",
                                  ("entry order never reached the broker", t["id"]))
                        self.db.x("UPDATE news SET acted=0 WHERE id=?", (t["news_id"],))
                        changed += 1
                        continue
                    self.db.x("UPDATE trades SET entry_order_id=? WHERE id=?", (o["id"], t["id"]))
                else:
                    o = self.broker.order(ref)
                if o["status"] == "filled":
                    self.db.x("UPDATE trades SET status='open',entry_qty=?,entry_price=?,entry_filled_at=? WHERE id=?",
                              (o["filled_qty"], o["filled_avg_price"], o["filled_at"], t["id"]))
                    changed += 1
                elif o["status"] in ("canceled", "expired", "rejected"):
                    self.db.x("UPDATE trades SET status='cancelled',exit_reason=? WHERE id=?",
                              (f"entry order {o['status']}", t["id"]))
                    self.db.x("UPDATE news SET acted=0 WHERE id=?", (t["news_id"],))
                    changed += 1
            else:
                o = self.broker.order(t["exit_order_id"])
                if o["status"] == "filled":
                    pnl = (o["filled_avg_price"] - t["entry_price"]) * o["filled_qty"]
                    pct = (o["filled_avg_price"] / t["entry_price"] - 1) * 100
                    self.db.x("UPDATE trades SET status='completed',exit_qty=?,exit_price=?,exit_filled_at=?,pnl=?,pnl_pct=? WHERE id=?",
                              (o["filled_qty"], o["filled_avg_price"], o["filled_at"], round(pnl, 2), round(pct, 3), t["id"]))
                    sources.record_outcome(self.db, t["source_id"], pct)   # learning
                    consensus.learn(self.db, t["news_id"], pct)            # the cross-checking families learn too
                    changed += 1
                elif o["status"] in ("canceled", "expired", "rejected"):
                    self.db.x("UPDATE trades SET status='open',exit_order_id=NULL WHERE id=?", (t["id"],))
        return f"{changed} trade state change(s)"

    # ---------- exits ----------
    def _exit_reason(self, t, price, now, cond, day, last_window_day):
        ret = (price / t["entry_price"] - 1) * 100
        age = cal.trading_days_elapsed(datetime.fromisoformat(t["entry_date"]).date(), day)
        # The scheduler only wakes every ~15 minutes and GitHub can delay a run, so end-of-day exits (hold limit,
        # window end) are allowed from 60 minutes before the close, not in the last few minutes.
        near_close = now >= cal.market_close_dt(day) - timedelta(minutes=60)
        bad = self.db.one("SELECT title FROM news WHERE symbol=? AND direction='avoid' AND score<=-0.3 "
                          "AND published_at>? LIMIT 1", (t["symbol"], t["entry_filled_at"] or t["entry_submitted_at"]))
        if day.isoformat() >= config.WINDOW_END and near_close:
            return "pilot window ends today: flatten"
        if ret <= -cond["stop_loss_pct"]:
            return f"stop-loss {ret:+.2f}%"
        if ret >= cond["take_profit_pct"]:
            return f"take-profit {ret:+.2f}%"
        if bad:
            return f"negative news after entry: {bad['title'][:90]}"
        past_midday = now.astimezone(cal.ET).time() >= time(11, 30)
        if age >= cond["max_hold_trading_days"] and past_midday:     # day 3: sell from midday, not only near the close
            return f"hold limit: {age} trading day(s) held (max {cond['max_hold_trading_days']})"
        if age > cond["max_hold_trading_days"]:
            return f"overdue hold limit ({age} trading days)"
        return None

    def exits(self, now):
        day = now.astimezone(cal.ET).date()
        if not cal.in_session(now):
            return "market closed"
        cond = self.conditions()
        pos = self.broker.positions()
        done = []
        for t in self.db.q("SELECT * FROM trades WHERE status='open'"):
            p = pos.get(t["symbol"])
            if not p:
                # Position gone but the trade is still open: an earlier run's exit filled before it was recorded.
                sent = self.broker.order_by_client(f"anch-x-{t['id']}")
                if sent and sent["status"] not in ("canceled", "expired", "rejected"):
                    self.db.x("UPDATE trades SET status='pending_exit',exit_order_id=?,exit_submitted_at=?,exit_reason=? WHERE id=?",
                              (sent["id"], now_iso(), "exit sent earlier, recovered from the broker", t["id"]))
                continue
            why = self._exit_reason(t, p["price"], now, cond, day, config.WINDOW_END)
            if not why:
                continue
            qty = min(t["entry_qty"], p["qty"])
            base = f"anch-x-{t['id']}"
            prior = self.broker.order_by_client(base)
            if prior and prior["status"] not in ("canceled", "expired", "rejected"):
                oid = prior["id"]          # an earlier run already sent this exit: adopt it, never sell twice
            else:
                oid = self.broker.sell_qty(t["symbol"], qty, base if prior is None else f"{base}-{uuid.uuid4().hex[:8]}")
            self.db.x("UPDATE trades SET status='pending_exit',exit_order_id=?,exit_submitted_at=?,exit_reason=? WHERE id=?",
                      (oid, now_iso(), why, t["id"]))
            done.append((t["symbol"], why))
        return f"exit orders: {done}"

    def snapshot(self, now):
        a = self.broker.account()
        pv = a["equity"] - a["cash"]
        self.db.x("INSERT INTO equity(at,day,equity,cash,positions_value) VALUES(?,?,?,?,?)",
                  (now_iso(), now.astimezone(cal.ET).date().isoformat(), a["equity"], a["cash"], pv))
        return f"equity {a['equity']:.2f}"

    # ---------- daily cost ----------
    def daily_cost(self, day_iso):
        r = self.db.one("SELECT COALESCE(SUM(cost_usd),0) c, COUNT(*) n, COALESCE(SUM(api_calls),0) a, "
                        "COALESCE(SUM(duration_s),0) d FROM runs WHERE day=?", (day_iso,))
        return {"day": day_iso, "runs": r["n"], "api_calls": r["a"], "seconds": round(r["d"], 1),
                "compute_usd": round(r["c"], 5), "hosting_usd": config.COST["hosting_usd_per_day"],
                "total_usd": round(r["c"] + config.COST["hosting_usd_per_day"], 5)}
