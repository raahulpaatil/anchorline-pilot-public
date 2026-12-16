"""One scheduler pass. tick() is idempotent: each named job runs once per day at its time, so running it
from a cron, by hand or locally does exactly the same thing and repeating it is harmless."""
from datetime import datetime, time as dtime, timedelta, timezone

from . import calendar_us as cal
from . import report

SCAN_EVERY = timedelta(minutes=12)     # a little under the 15-minute cron so run-time jitter never skips a scan
REPORT_FROM = dtime(8, 30)             # ET. = 19:00 IST. Leaves an hour of slack before the 09:30 ET open
                                       # for GitHub's scheduled-run delays; the report must be out before the open.


def _t(h, m):
    return dtime(h, m)


# Seconds a call must still have before an optional step may start (a Vercel Hobby call is cut off at 60 s).
# Exits and reconcile always run; they are short and protect money. Everything else yields to them.
NEED_MAIL, NEED_SCAN, NEED_REPORT, NEED_SNAPSHOT = 12.0, 22.0, 8.0, 4.0


def tick(p, now=None):
    now = now or datetime.now(timezone.utc)
    et = now.astimezone(cal.ET)
    day, t = et.date(), et.time()
    mail_on = getattr(p.mail, "enabled", True)
    if mail_on and p.left() > NEED_MAIL:
        p.run_job("mail", day, p.poll_mail)
    if not (cal.is_trading_day(day) and p.in_window(day)):
        return
    d = day.isoformat()
    close = cal.market_close_dt(day)

    # Pre-open scans repeat from 08:00 ET so the overnight filing backlog is read before the open.
    if _t(8, 0) <= t < _t(9, 31) and not cal.in_session(now):
        last = p.db.kv_get("last_scan_at")
        if (last is None or now - datetime.fromisoformat(last) >= SCAN_EVERY) and p.left() > NEED_SCAN:
            p.db.kv_set("last_scan_at", now.isoformat())
            p.run_job("scan_pre", day, lambda: p.scan(now))

    # The report is due before the 09:30 ET open (= 20:00 IST). It goes out on the first tick after REPORT_FROM,
    # quiet days included.
    if mail_on and t >= REPORT_FROM and now < close and not p.db.job_done(d, "report") and p.left() > NEED_REPORT:
        if p.run_job("report", day, lambda: report.send(p, now)):
            p.db.mark_job(d, "report")          # only once it really went out; a failed send is retried next tick

    if cal.in_session(now):
        # Money first: settle fills and send exits, then look for news, then enter.
        p.run_job("reconcile", day, lambda: p.reconcile(now))
        p.run_job("exits", day, lambda: p.exits(now))
        last = p.db.kv_get("last_scan_at")
        due = last is None or now - datetime.fromisoformat(last) >= SCAN_EVERY
        if t >= _t(9, 31) and due and p.left() > NEED_SCAN:
            p.db.kv_set("last_scan_at", now.isoformat())
            p.run_job("scan", day, lambda: p.scan(now))
            p.run_job("enter", day, lambda: p.enter(now))
        p.run_job("reconcile", day, lambda: p.reconcile(now))
        slot = f"snap_{t.hour:02d}{t.minute // 30}"
        if not p.db.job_done(d, slot) and p.left() > NEED_SNAPSHOT:
            if p.run_job("snapshot", day, lambda: p.snapshot(now)):
                p.db.mark_job(d, slot)

    if now >= close + timedelta(minutes=5) and not p.db.job_done(d, "eod"):
        ok = p.run_job("reconcile", day, lambda: p.reconcile(now))
        ok = p.run_job("snapshot", day, lambda: p.snapshot(now)) and ok
        if ok:
            p.db.mark_job(d, "eod")
