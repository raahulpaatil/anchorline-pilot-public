"""The evening email: sent before the 09:30 ET open, quiet days included."""
import html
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


def _context(pilot, now):
    """Everything a report needs, gathered once; the text and HTML renderings both read from it."""
    db, et = pilot.db, now.astimezone(cal.ET)
    day = et.date()
    last = db.kv_get("last_report_at", "1970-01-01T00:00:00+00:00")
    cond = pilot.conditions()
    new_entries = db.q("SELECT * FROM trades WHERE entry_submitted_at>? AND status!='cancelled' ORDER BY id", (last,))
    new_exits = db.q("SELECT * FROM trades WHERE exit_filled_at IS NOT NULL AND exit_submitted_at>? AND status='completed' ORDER BY id", (last,))
    opens = db.q("SELECT * FROM trades WHERE status IN ('open','pending_exit','pending_entry') ORDER BY id")
    done_n = pilot.completed_count()
    acct = pilot.broker.account()
    plan = pilot.candidates(now, cond)
    plan = [n for n in plan if n["symbol"] not in pilot._held_symbols()]
    prev_day = cal.prev_trading_day(day).isoformat()
    return {"db": db, "day": day, "cond": cond, "new_entries": new_entries, "new_exits": new_exits, "opens": opens,
            "done_n": done_n, "acct": acct, "pnl_total": acct["equity"] - 100000.0, "plan": plan,
            "quiet": not new_entries and not new_exits, "late": now >= cal.market_open_dt(day),
            "prev_day": prev_day, "cost": pilot.daily_cost(prev_day), "pilot": pilot, "now": now}


def headline(c):
    """One sentence that answers 'what do I need to know?' before anything else is read."""
    n_in, n_out, plan, cond = len(c["new_entries"]), len(c["new_exits"]), c["plan"], c["cond"]
    bits = []
    if n_in:
        bits.append(f"bought {n_in}")
    if n_out:
        bits.append(f"closed {n_out}")
    done = " and ".join(bits) if bits else "no trades since the last report"
    if not cond["trading_enabled"]:
        ahead = "New trades are paused by your instruction."
    elif plan:
        ahead = f"{len(plan)} candidate{'s' if len(plan) != 1 else ''} cleared the {cond['min_signal_score']:.2f} bar for today's open."
    else:
        ahead = "Nothing clears the bar yet; the system keeps scanning and buys only on a verified catalyst."
    open_n = len(c["opens"])
    held = f" {open_n} position{'s' if open_n != 1 else ''} still open." if open_n else ""
    return f"{done[0].upper() + done[1:]}.{held} {ahead}"


def build(pilot, now):
    c = _context(pilot, now)
    db, day, cond, new_entries, new_exits, opens = c["db"], c["day"], c["cond"], c["new_entries"], c["new_exits"], c["opens"]
    done_n, acct, pnl_total, plan = c["done_n"], c["acct"], c["pnl_total"], c["plan"]
    quiet, late, prev_day, cost = c["quiet"], c["late"], c["prev_day"], c["cost"]

    L = []
    if late:
        L.append("NOTE: this report is going out after the 09:30 ET open (the system started late).\n")
    L.append(f"Anchorline pilot report for the US session of {day:%A %d %B %Y} "
             f"(opens {cal.market_open_dt(day).astimezone(cal.IST):%H:%M} IST).")
    L.append(headline(c) + "\n")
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
            L.append(f"  - {d['at'][:16]}Z '{d['subject']}': " + "; ".join(directives.human(json.loads(d['changes'])) or ["no rule recognised"]) +
                     (f"  | not understood, not acted on: {'; '.join(json.loads(d['note']))}" if d["note"] != "[]" else ""))
        L.append("  Rules now in force: " + "; ".join(directives.rules_in_force(cond)))
        L.append("")
    L.append(f"Cost of running the system on {prev_day}: ${cost['total_usd']:.4f} "
             f"({cost['runs']} runs, {cost['api_calls']} API calls, {cost['seconds']}s compute).")
    L.append("\nPaper trading only. Nothing here is investment advice.")
    subject = (f"Anchorline report {day:%d %b}: " +
               ("quiet day, nothing traded" if quiet else f"{len(new_entries)} bought, {len(new_exits)} closed") +
               f" | {done_n}/{config.TARGET_COMPLETED_TRADES} trades done | equity ${acct['equity']:,.0f}")
    return subject, "\n".join(L), quiet


DASHBOARD_URL = "https://anchorline-pilot-public.vercel.app/"
NAVY, INK, MUTED, LINE, PAGE = "#191919", "#191919", "#666464", "#e4e2e2", "#f4f3f3"   # NAVY = ink; PAGE = panel tone
ACCENT = "#5b4bb7"
SERIF = "Georgia,'Times New Roman',serif"
GOOD, BAD = "#166534", "#991b1b"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


def _e(x):
    return html.escape(str(x), quote=True)


def _link(url, label):
    u = str(url or "")
    if not u.startswith(("http://", "https://")):
        return _e(label)
    return f'<a href="{_e(u)}" style="color:#352a7d;text-decoration:underline">{_e(label)}</a>'


def _money(v, signed=False):
    return f"{v:+,.2f}" if signed else f"{v:,.2f}"


def _pnl(v, pct=None):
    colour, arrow = (GOOD, "\u25b2") if v >= 0 else (BAD, "\u25bc")           # sign and arrow, never colour alone
    extra = f" ({pct:+.2f}%)" if pct is not None else ""
    sign = "+" if v >= 0 else "-"
    return f'<span style="color:{colour};font-weight:600">{arrow} {sign}${abs(v):,.2f}{extra}</span>'


def _section(title, inner, note=""):
    n = f'<div style="font-size:12px;color:{MUTED};margin:2px 0 8px">{note}</div>' if note else ""
    return (f'<tr><td style="padding:22px 28px 0"><div style="font-size:15px;'
            f'color:{INK};font-weight:700;border-bottom:1px solid {LINE};padding-bottom:6px">{_e(title)}</div>{n}'
            f'<div style="padding-top:10px">{inner}</div></td></tr>')


def _table(head, rows, widths=None):
    th = "".join(f'<th align="left" style="font-size:11px;color:{MUTED};font-weight:600;padding:6px 8px 6px 0;'
                 f'border-bottom:1px solid {LINE}">{_e(h)}</th>' for h in head)
    body = ""
    for r in rows:
        body += "<tr>" + "".join(f'<td valign="top" style="font-size:13px;color:{INK};padding:8px 8px 8px 0;'
                                 f'border-bottom:1px solid {LINE}">{cell}</td>' for cell in r) + "</tr>"
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse"><tr>{th}</tr>{body}</table>'


def _kpi(label, value, sub=""):
    return (f'<td width="50%" valign="top" style="padding:0 6px 8px 0"><div style="background:{PAGE};border-radius:8px;padding:12px 12px">'
            f'<div style="font-size:12px;color:{MUTED}">{_e(label)}</div>'
            f'<div style="font-family:{SERIF};font-size:24px;font-weight:400;color:{NAVY};margin-top:2px">{value}</div>'
            f'<div style="font-size:12px;color:{MUTED};margin-top:2px">{sub}</div></div></td>')


def _para(text):
    return f'<div style="font-size:13px;color:{INK};line-height:1.5;padding:3px 0">{text}</div>'


def build_html(pilot, now):
    """The same report as build(), laid out as an email-safe HTML page: tables and inline CSS only, 640 px wide,
    system fonts, no images or scripts. Every dynamic value is escaped; only http(s) links are made clickable."""
    c = _context(pilot, now)
    db, day, cond, acct = c["db"], c["day"], c["cond"], c["acct"]
    done_n, target = c["done_n"], config.TARGET_COMPLETED_TRADES
    opens_at = cal.market_open_dt(day).astimezone(cal.IST)
    pct = min(100, round(100 * done_n / target))
    rows = []

    if c["late"]:
        rows.append(f'<tr><td style="padding:14px 28px 0"><div style="background:#f4f3f3;color:#191919;border-radius:6px;'
                    f'padding:10px 12px;font-size:13px"><b>Late report.</b> This went out after the 09:30 ET open '
                    f'(the system started late).</div></td></tr>')

    if pct <= 0:
        bar = f'<td height="6" style="background:{LINE};border-radius:3px"></td>'
    elif pct >= 100:
        bar = f'<td height="6" style="background:{ACCENT};border-radius:3px"></td>'
    else:
        bar = (f'<td height="6" width="{pct}%" style="background:{ACCENT};border-radius:3px"></td>'
               f'<td height="6" width="{100 - pct}%" style="background:{LINE};border-radius:3px"></td>')
    rows.append(f'<tr><td style="padding:20px 28px 0"><div style="font-size:17px;line-height:1.45;font-weight:600;color:{INK}">'
                f'{_e(headline(c))}</div></td></tr>')
    k1 = _kpi("Equity", f"${_money(acct['equity'])}", _pnl(c["pnl_total"]) + " vs $100,000")
    k2 = _kpi("Cash", f"${_money(acct['cash'])}", "settled, never margin")
    k3 = _kpi("Round trips", f"{done_n} / {target}",
              f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{bar}</tr></table>')
    k4 = _kpi("Catalyst bar", f"{cond['min_signal_score']:.2f}", "minimum score to trade")
    # two by two, so a phone never squeezes four cards into one row
    rows.append(f'<tr><td style="padding:16px 28px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
                f'<tr>{k1}{k2}</tr><tr>{k3}{k4}</tr></table></td></tr>')

    # activity
    def trade_row(t):
        why = (_link(t["news_url"], t["news_title"]) if t.get("news_url") else _e(t["news_title"]))
        score = (f'score {t["catalyst_score"]:+.2f}' if t.get("catalyst_score") is not None else "score n/a")
        if t["status"] == "completed":
            money = (f'bought {t["entry_qty"]:.3f} @ ${t["entry_price"]:.2f}<br>sold @ ${t["exit_price"]:.2f}<br>' +
                     _pnl(t["pnl"], t["pnl_pct"]))
            return [f"<b>{_e(t['symbol'])}</b>", f'{why}<div style="color:{MUTED};font-size:12px">{_e(score)}. Exit: {_e(t["exit_reason"])}</div>', money]
        return [f"<b>{_e(t['symbol'])}</b>", f'{why}<div style="color:{MUTED};font-size:12px">{_e(score)}</div>',
                f'{_e(t["status"].replace("_", " "))}<br>~${t["entry_notional"]:.0f}']
    if c["new_entries"]:
        rows.append(_section("Bought since the last report",
                             _table(["Stock", "Why (news that triggered it)", "Detail"], [trade_row(t) for t in c["new_entries"]])))
    if c["new_exits"]:
        rows.append(_section("Sold since the last report",
                             _table(["Stock", "Why it was bought and how it ended", "Result"], [trade_row(t) for t in c["new_exits"]])))
    if c["quiet"]:
        reasons = quiet_reasons(pilot, now, cond, c["plan"])
        rows.append(_section("A quiet period: nothing was done",
                             "".join(_para("&bull; " + _e(r)) for r in reasons),
                             "A trade without a good reason is worse than no trade."))

    # open positions
    if c["opens"]:
        import datetime as _dt
        orows = []
        for t in c["opens"]:
            age = cal.trading_days_elapsed(_dt.datetime.fromisoformat(t["entry_date"]).date(), day)
            orows.append([f"<b>{_e(t['symbol'])}</b>", f"day {age} of {cond['max_hold_trading_days']}",
                          _link(t.get("news_url"), (t["news_title"] or "")[:110])])
        rows.append(_section("Open positions", _table(["Stock", "Held", "Entered because"], orows)))

    # plan
    plan = c["plan"][:5]
    if plan:
        prow = [[f"<b>{_e(n['symbol'])}</b>", f"{n['score']:+.2f}", _link(n["url"], n["title"][:110])] for n in plan]
        rows.append(_section("Plan for the open", _table(["Stock", "Score", "Headline"], prow),
                             f"Signals at or above the bar of {cond['min_signal_score']:.2f}, not yet executed."))
    else:
        rows.append(_section("Plan for the open",
                             _para("None yet. The system keeps scanning through the session and enters only on a "
                                   "verified catalyst whose article link opens logged out.")))

    # sources
    srcs = db.q("SELECT * FROM sources ORDER BY status, id")
    followed = [s for s in srcs if s["status"] == "followed"]
    dropped = [s for s in srcs if s["status"] == "dropped"]
    cand = [s for s in srcs if s["status"] == "candidate"]
    summary = f"{len(followed)} followed &middot; {len(dropped)} dropped &middot; {len(cand)} not yet probed"
    inner = ""
    if followed:
        inner += _table(["Source", "Trust", "Closed trades"],
                        [[_e(s["id"]), f"{sources.trust_of(s):.2f}", str(s["trades_n"])] for s in followed])
    if dropped:
        shown = dropped[:6]
        more = f"; and {len(dropped) - 6} more (see the dashboard)" if len(dropped) > 6 else ""
        inner += f'<div style="font-size:12px;color:{MUTED};padding-top:10px"><b>Dropped:</b> ' + "; ".join(
            f"{_e(s['id'])} ({_e(s['status_reason'])})" for s in shown) + more + "</div>"
    if cand and not followed:
        inner += _para("No scan has probed the sources yet; the first scan runs from 08:00 ET.")
    rows.append(_section("Sources", inner or _para("No sources yet."),
                         f"{summary}. Trust falls after a source leads the system to a losing trade."))

    # directives
    ds = db.q("SELECT d.at,d.changes,d.note,e.subject FROM directives d LEFT JOIN emails e ON e.message_id=d.email_id ORDER BY d.id")
    if ds:
        d_html = _table(["When (UTC)", "Instruction", "Applied"],
                        [[_e(d["at"][:16]), _e(d["subject"] or ""), "<br>".join(_e(x) for x in directives.human(json.loads(d["changes"])) or ["No rule recognised"]) +
                          (f'<div style="color:{BAD};font-size:12px">Not understood, not acted on: {_e("; ".join(json.loads(d["note"])))}</div>'
                           if d["note"] != "[]" else "")] for d in ds])
        rows.append(_section("Condition changes in force", d_html,
                             "Rules now in force: " + _e("; ".join(directives.rules_in_force(cond)))))

    cost = c["cost"]
    rows.append(f'<tr><td style="padding:22px 28px 0"><div style="font-size:12px;color:{MUTED};border-top:1px solid {LINE};'
                f'padding-top:12px">Cost of running the system on {_e(c["prev_day"])}: <b>${cost["total_usd"]:.4f}</b> '
                f'({cost["runs"]} runs, {cost["api_calls"]} API calls, {cost["seconds"]}s compute).</div></td></tr>')

    header = (f'<tr><td style="padding:26px 28px 18px;border-bottom:1px solid {LINE}">'
              f'<div style="font-size:13px;color:{MUTED};font-weight:600">'
              f'Anchorline Capital &middot; Pilot report</div>'
              f'<div style="font-family:{SERIF};font-size:30px;line-height:36px;font-weight:400;color:{INK};margin-top:6px">{day:%A %d %B %Y}</div>'
              f'<div style="font-size:13px;color:{MUTED};margin-top:6px">US session opens {opens_at:%H:%M} IST (09:30 ET). '
              f'Paper trading account.</div></td></tr>')
    footer = (f'<tr><td style="padding:22px 28px 26px"><div style="font-size:12px;color:{MUTED};line-height:1.5">'
              f'Live dashboard: {_link(DASHBOARD_URL, DASHBOARD_URL)}<br>'
              f'Paper trading only. Nothing here is investment advice.</div></td></tr>')
    pre = f"{headline(c)} {done_n} of {target} trades done."
    return (f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="color-scheme" content="light"><title>Anchorline pilot report</title></head>'
            f'<body style="margin:0;padding:0;background:#ffffff;font-family:{FONT};color:{INK}">'
            f'<div style="display:none;max-height:0;overflow:hidden;opacity:0">{_e(pre)}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff"><tr>'
            f'<td align="center" style="padding:24px 12px"><table role="presentation" width="640" cellpadding="0" cellspacing="0" '
            f'style="width:100%;max-width:640px;background:#ffffff;border-radius:10px;border:1px solid {LINE};background:#ffffff">'
            f'{header}{"".join(rows)}{footer}</table></td></tr></table></body></html>')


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
    try:
        page = build_html(pilot, now)
    except Exception as e:  # noqa: BLE001 - a layout problem must never cost the report: send the plain text alone
        page = None
        print(f"report: HTML layout failed ({type(e).__name__}); sending plain text only")
    to, cc = config.report_to(), config.report_cc()
    try:
        pilot.mail.send(to, subject, body, html=page, cc=cc)
    except Exception as e:                      # a problem with the second recipient must not cost the primary delivery
        if not cc:
            raise
        print(f"report: cc failed ({type(e).__name__}); sending to {to} alone")
        pilot.mail.send(to, subject, body, html=page)
        cc = None
    print(f"report: to {to}, cc {'set' if cc else 'none'}")   # public Actions logs: never print the Cc address
    pilot.db.x("INSERT OR REPLACE INTO reports(day,sent_at,subject,body,quiet) VALUES(?,?,?,?,?)",
               (day.isoformat(), now_iso(), subject, body, int(quiet)))
    pilot.db.kv_set("last_report_at", now_iso())
    return subject
