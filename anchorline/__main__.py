"""Entry points. `tick` is the one that matters: a scheduled run, a manual run and a local run all do exactly this.

  python -m anchorline tick     one idempotent scan-and-trade pass; loads data/state.sql, saves it, writes data/state.json
  python -m anchorline check    verify the paper-only guard, keys, data feed and mailbox (prints no secrets, sends nothing)
  python -m anchorline export   rebuild data/state.json from data/state.sql (no network, no trading)

Configuration is environment variables only (see .env.example); locally a gitignored .env is read, on GitHub
the same names come from Actions secrets.
"""
import sys
from datetime import datetime, timezone

from . import config, export, scheduler, store
from .broker import AlpacaPaper, BrokerError
from .engine import Pilot
from .mailer import Mailbox, open_mailbox
from .net import Http

REQUIRED = ["ALPACA_KEY_ID", "ALPACA_SECRET_KEY"]      # mail is optional: trading never waits on the mailbox


def missing_config():
    import os
    return [k for k in REQUIRED if not os.environ.get(k)]       # names only, never values


def _fail(msg):
    print(f"::error::{msg}")            # GitHub shows this as a red annotation on the run
    print("FAILED: " + msg)


def run(broker, mailbox, http, now, resolver=None):
    """Load state, preflight the broker, run one scheduler pass, ALWAYS save state and rebuild state.json.
    Used by `tick` with the real clients and by the tests with fakes, so the two cannot drift apart."""
    db = store.load()
    failed = []
    try:
        try:
            acct = broker.account()                              # preflight: proves the key pair works before any job
        except BrokerError as e:
            _fail(f"ALPACA AUTH/CONNECTION FAILED on the paper account: {e}. Check ALPACA_KEY_ID and ALPACA_SECRET_KEY "
                  "are a paper pair (not live) and have no stray spaces.")
            return 3
        print(f"alpaca paper ok: status={acct['status']} equity={acct['equity']:.2f} settled_cash={acct['settled_cash']:.2f}")
        if not mailbox.enabled:
            print("::warning::No mailbox configured (GOOGLE_* or MAIL_*): no evening report will be sent and Karthik's emails "
                  "cannot be read until they are. Scanning and trading continue.")
            print("WARNING: mailbox not configured; report and mail poll skipped, trading continues")
        pilot = Pilot(db, broker, http, mailbox, resolver)
        pilot.checkpoint = lambda urgent=False: store.save(db)
        before = (db.one("SELECT COALESCE(MAX(id),0) m FROM runs") or {"m": 0})["m"]
        scheduler.tick(pilot, now)
        failed = db.q("SELECT job,note FROM runs WHERE id>? AND ok=0", (before,))
    finally:
        store.save(db)                                           # state.sql and state.json are written with or without mail
        export.write(db, store.state_dir(), now)
    for r in failed:
        _fail(f"job '{r['job']}' failed: {r['note']}")
    print("tick done", now.isoformat(timespec="seconds"), "jobs failed:", len(failed))
    return 1 if failed else 0


def tick(now=None):
    gone = missing_config()
    if gone:
        _fail("secrets not set (names only): " + ", ".join(gone) + ". Add them under Settings > Secrets and variables > Actions (locally: .env).")
        return 2
    return run(AlpacaPaper(), open_mailbox(), Http(), now or datetime.now(timezone.utc))      # AlpacaPaper refuses non-paper hosts


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "tick":
        return tick()
    if cmd == "export":
        export.write(store.load(), store.state_dir())
        print("wrote", store.state_dir() + "/state.json")
        return 0
    if cmd == "check":
        print("paper guard:", config.assert_paper(config.broker_base_url()))
        b = AlpacaPaper()
        a = b.account()
        print("account status:", a["status"], "equity:", a["equity"], "settled cash:", a["settled_cash"])
        print("price data ok, AAPL last:", b.last_price("AAPL"))
        liq = b.liquidity("AAPL")
        print("volume data ok, feed:", liq["feed"], "days:", liq["days"])
        mb = open_mailbox()
        if mb.enabled:
            info = mb.verify()
            how = "Gmail API (OAuth)" if type(mb).__name__ == "GmailMailbox" else "SMTP and IMAP"
            print(f"mailbox: {how} login ok (nothing sent); spam folder:", (info or {}).get("spam_folder"))
        else:
            print("mailbox: not configured (optional): reports and email directives are off")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
