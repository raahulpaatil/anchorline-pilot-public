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
from .broker import AlpacaPaper
from .engine import Pilot
from .mailer import Mailbox
from .net import Http

REQUIRED = ["ALPACA_KEY_ID", "ALPACA_SECRET_KEY", "MAIL_ADDRESS", "MAIL_PASSWORD"]


def missing_config():
    import os
    return [k for k in REQUIRED if not os.environ.get(k)]       # names only, never values


def tick(now=None):
    gone = missing_config()
    if gone:
        print("cannot run: these environment variables / Actions secrets are not set: " + ", ".join(gone))
        return 2
    now = now or datetime.now(timezone.utc)
    db = store.load()
    try:
        pilot = Pilot(db, AlpacaPaper(), Http(), Mailbox())     # AlpacaPaper refuses anything but the paper host
        pilot.checkpoint = lambda: store.save(db)
        scheduler.tick(pilot, now)
    finally:
        store.save(db)
        export.write(db, store.state_dir(), now)
    print("tick done", now.isoformat(timespec="seconds"))
    return 0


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
        info = Mailbox().verify()
        print("mailbox: SMTP and IMAP login ok (nothing sent); spam folder:", (info or {}).get("spam_folder"))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
