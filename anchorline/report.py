"""The evening email: sent before the 09:30 ET open, quiet days included."""
import json
from datetime import timedelta

from . import calendar_us as cal
from . import config, directives, sources
from .db import now_iso


def _score(t):
    if t.get("catalyst_score") is None:
        return "catalyst score n/a"
    return f"catalyst score {t['catalyst_score']:+.2f} (bar in force {t['min_score']:.2f})"


def _fmt_trade_line(t):
    if t["status"] == "completed":
        return (f"  - {t['symbol']}: bought {t['entry_qty']:.3f} @ ${t['entry_price']:.2f}, sold @ ${t['exit_price']:.2f} "
                f"=> {t['pnl']:+.2f} USD ({t['pnl_pct']:+.2f}%). Exit: {t['exit_reason']}\n"
                f"      {_score(t)}\n"
                f"      Why bought: {t['news_title']}\n      Evidence: {t['news_url']}")
    return (f"  - {t['symbol']}: {t['status']}, ~${t['entry_notional']:.0f}, {_score(t)}. Why: {t['news_title']}\n"
            f"      Evidence: {t['news_url']}")


def build(pilot, now):
    db, et = pilot.db, now.astimezone(cal.ET)
    day = et.date()
    last = db.kv_get("last_report_at", "1970-01-01T00:00:00+00:00")
    cond = pilot.conditions()
    new_entries = db.q("SELECT * FROM trades WHERE entry_submitted_at>? AND status!='cancelled' ORDER BY id", (last,))
    new_exits = db.q("SELECT * FROM trades WHERE exit_filled_at IS NOT NULL AND exit_submitted_at>? AND status='completed' ORDER BY id", (last,))
    opens = db.q("SELECT * FROM trades WHERE status IN ('open','pending_exit','pending_entry') ORDER BY id")
    done_n = pilot.completed_count()
    acct = pilot.broker.account()
    pnl_total = acct["equity"] - 100000.0
    plan = pilot.candidates(now, cond)
    plan = [n for n in plan if n["symbol"] not in pilot._held_symbols()]
    quiet = not new_entries and not new_exits
    late = now >= cal.market_open_dt(day)
    prev_day = cal.prev_trading_day(day).isoformat()
    cost = pilot.daily_cost(prev_day)

    L = []
    if late:
        L.append("NOTE: this report is going out after the 09:30 ET open (the system started late).\n")
    L.append(f"Anchorline pilot report for the US session of {day:%A %d %B %Y} "
             f"(opens {cal.market_open_dt(day).astimezone(cal.IST):%H:%M} IST).")
    L.append(f"Paper portfolio: equity ${acct['equity']:,.2f} ({pnl_total:+,.2f} vs $100,000), cash ${acct['cash']:,.2f}.")
    L.append(f"Completed round trips so far: {done_n} of {config.TARGET_COMPLETED_TRADES} target "
             f"(a completed trade = entry and exit both filled at the broker).\n")

    if new_entries:
        L.append("BOUGHT since the last report:")
        L += [_fmt_trade_line(t) for t in new_entries]
    if new_exits:
        L.append("SOLD / CLOSED since the last report:")
        L += [_fmt_trade_line(t) for t in new_exits]
    if quiet:
        L.append("NOTHING WAS DONE since the last report. Why:")
        L += [f"  - {r}" for r in quiet_reasons(pilot, now, cond, plan)]
    L.append("")

    if opens:
        L.append("OPEN POSITIONS:")
        for t in opens:
            age = cal.trading_days_elapsed(__import__("datetime").datetime.fromisoformat(t["entry_date"]).date(), day)
            L.append(f"  - {t['symbol']} held {age} trading day(s) of max {cond['max_hold_trading_days']}; "
                     f"entered for: {t['news_title'][:100]}")
        L.append("")

    L.append(f"PLAN FOR TODAY'S OPEN (signals at or above the catalyst bar of {cond['min_signal_score']:.2f}, not yet executed):")
    if plan[:5]:
        for n in plan[:5]:
            L.append(f"  - {n['symbol']} catalyst score {n['score']:+.2f} (bar {cond['min_signal_score']:.2f}): "
                     f"{n['title'][:100]}\n      {n['url']}")
    else:
        L.append("  - none yet; the system keeps scanning during the session and enters only on a verified catalyst.")
    L.append("")

    srcs = db.q("SELECT * FROM sources ORDER BY status, id")
    L.append("SOURCES (followed / dropped, and trust after learning from closed trades):")
    for s in srcs:
        L.append(f"  - {s['id']}: {s['status']}, trust {sources.trust_of(s):.2f} "
                 f"({s['trades_n']} closed trades). {s['status_reason']}")
    L.append("")

    ds = db.q("SELECT d.at,d.changes,d.note,e.subject FROM directives d LEFT JOIN emails e ON e.message_id=d.email_id ORDER BY d.id")
    if ds:
        L.append("CONDITION CHANGES IN FORCE (from your emails):")
        for d in ds:
            L.append(f"  - {d['at'][:16]}Z '{d['subject']}': {d['changes']}" +
                     (f"  | not understood, not acted on: {d['note']}" if d["note"] != "[]" else ""))
        L.append(f"  Effective rules: {json.dumps(cond)}")
        L.append("")
    L.append(f"Cost of running the system on {prev_day}: ${cost['total_usd']:.4f} "
             f"({cost['runs']} runs, {cost['api_calls']} API calls, {cost['seconds']}s compute).")
    L.append("\nPaper trading only. Nothing here is investment advice.")
    subject = (f"Anchorline report {day:%d %b}: " +
               ("nothing done" if quiet else f"{len(new_entries)} bought, {len(new_exits)} closed") +
               f" | {done_n}/{config.TARGET_COMPLETED_TRADES} round trips")
    return subject, "\n".join(L), quiet


def quiet_reasons(pilot, now, cond, plan):
    db = pilot.db
    since = (now - timedelta(hours=24)).astimezone(__import__("datetime").timezone.utc).isoformat()
    total = db.one("SELECT COUNT(*) c FROM news WHERE fetched_at>? AND direction!='none'", (since,))["c"]
    bad_link = db.one("SELECT COUNT(*) c FROM news WHERE acted=-1")["c"]
    over = db.one("SELECT COUNT(*) c FROM news WHERE direction='long' AND score>=?", (cond["min_signal_score"],))["c"]
    r = []
    if not cond["trading_enabled"]:
        r.append("new entries are paused by your instruction.")
    r.append(f"{total} news items with a tradable ticker were scored in the last 24h; "
             f"{over} cleared the catalyst bar ({cond['min_signal_score']:.2f}).")
    if bad_link:
        r.append(f"{bad_link} candidate(s) were rejected because the article link would not open logged-out.")
    near = db.q("SELECT symbol,score,title FROM news WHERE direction='long' AND score<? AND fetched_at>? "
                "ORDER BY score DESC LIMIT 2", (cond["min_signal_score"], since))
    for n in near:
        r.append(f"near miss, not traded: {n['symbol']} scored {n['score']:+.2f}: {n['title'][:80]}")
    if not plan:
        r.append("no un-held, verified catalyst is waiting for the open; a trade without a good reason is worse than none.")
    return r


def send(pilot, now):
    day = now.astimezone(cal.ET).date()
    subject, body, quiet = build(pilot, now)
    to, cc = config.report_to(), config.report_cc()
    try:
        pilot.mail.send(to, subject, body, cc=cc)
    except Exception as e:                      # a problem with the second recipient must not cost the primary delivery
        if not cc:
            raise
        print(f"report: cc {cc} failed ({e}); sending to {to} alone")
        pilot.mail.send(to, subject, body)
        cc = None
    print(f"report: to {to} cc {cc or 'none'}")   # the log names both recipients
    pilot.db.x("INSERT OR REPLACE INTO reports(day,sent_at,subject,body,quiet) VALUES(?,?,?,?,?)",
               (day.isoformat(), now_iso(), subject, body, int(quiet)))
    pilot.db.kv_set("last_report_at", now_iso())
    return subject
