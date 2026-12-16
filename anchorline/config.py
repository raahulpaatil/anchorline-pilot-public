"""Configuration, defaults and the paper-only guard.

Secrets come only from environment variables. Nothing here prints or stores them.
"""
import os
import re
from urllib.parse import urlparse

def _load_dotenv(path=".env"):
    """Minimal .env reader (KEY=VALUE lines). Real environment variables win. Never prints values."""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

PAPER_HOST = "paper-api.alpaca.markets"
DATA_HOST = "data.alpaca.markets"
CONTACT = "squad_1@pg27.mesaschool.co"          # the only address used anywhere
KARTHIK_ADDRESS = "squad_1@pg27.mesaschool.co"  # exact match required for directives
USER_AGENT = f"AnchorlinePilot/1.0 ({CONTACT})"

# Pilot window (inclusive). Trading outside it is refused.
WINDOW_START = "2026-12-14"
WINDOW_END = "2026-12-18"

# Tunable conditions. Karthik's emails override these at runtime (see directives.py).
DEFAULT_CONDITIONS = {
    "max_position_pct": 10.0,      # hard ceiling from the brief; directives may only lower it
    "target_position_pct": 7.0,    # normal size of one entry, % of equity
    "cash_floor_pct": 5.0,         # cash never allowed below this % of equity
    "max_hold_trading_days": 3,    # hard ceiling from the brief; directives may only lower it
    # Catalyst bar. Set to 0.30 by the owner (20 completed trades is graded). It is stored with
    # every trade. Do NOT change it without the owner's approval; emails cannot change it (directives.py ignores it).
    "min_signal_score": 0.30,
    "max_new_entries_per_day": 8,
    "take_profit_pct": 2.0,
    "stop_loss_pct": 1.5,
    "trading_enabled": True,
    "blocked_symbols": [],
    "min_price": 3.0,
}

# Liquidity filter. A name that fails any rule is not traded, and the failed rule is recorded.
LIQUIDITY = {
    "exchanges": ["NYSE", "NASDAQ", "AMEX", "ARCA", "NYSEARCA", "BATS"],   # no OTC
    "min_price": 5.0,                    # USD, last trade
    "min_avg_dollar_volume": 10_000_000, # 20-day average daily dollar volume (consolidated tape)
    "min_avg_dollar_volume_iex": 500_000,  # used only if consolidated bars are unavailable (IEX is ~2-3% of volume)
    "max_order_pct_of_adv": 0.5,         # order notional may be at most this % of average daily dollar volume
    "lookback_days": 20,
}


def liquidity_rule_text():
    L = LIQUIDITY
    return (f"listed on {'/'.join(L['exchanges'][:4])}; price >= ${L['min_price']:.0f}; {L['lookback_days']}-day average "
            f"dollar volume >= ${L['min_avg_dollar_volume']:,}; order <= {L['max_order_pct_of_adv']}% of that volume")


BROKER_CEILINGS ={"max_position_pct": 10.0, "max_hold_trading_days": 3}
MIN_CASH_FLOOR_PCT = 2.0         # emails may lower the 5% floor, never below this
TARGET_COMPLETED_TRADES = 20

# Cost model: every run record stores its real duration; these rates turn it into dollars (all configurable).
# Compute is priced at GitHub's published list rate for a Linux runner, $0.008/min (it is free on a public repo, so
# this is the honest "what it would cost" figure). Hosting is $0: Actions and Vercel's free tier. No LLM is called.
COST = {
    "hosting_usd_per_day": float(os.environ.get("HOSTING_USD_PER_DAY", "0")),
    "compute_usd_per_second": float(os.environ.get("COMPUTE_USD_PER_SEC", str(0.008 / 60))),
    "usd_per_1k_llm_tokens": float(os.environ.get("USD_PER_1K_LLM_TOKENS", "0.006")),
}

# Representative family dashboard: one family's share of the portfolio.
# Equal split across the families in the pilot: the exact fraction, never a rounded figure. Only the resulting share
# is published; the family view carries nothing about any other family.
FAMILY_COUNT = 14
FAMILY = {"name": "Representative family", "share_pct": 100.0 / FAMILY_COUNT}

DB_PATH = os.environ.get("ANCHORLINE_DB", "anchorline.db")


def ssl_context():
    """Verified TLS everywhere. Uses the OS CA bundle when Python's own is missing (macOS python.org builds)."""
    import ssl
    ctx = ssl.create_default_context()
    if not ctx.get_ca_certs():
        for p in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
            if os.path.exists(p):
                ctx.load_verify_locations(cafile=p)
                break
    return ctx


class PaperGuardError(RuntimeError):
    pass


def assert_paper(base_url: str) -> str:
    """Refuse to run unless the trading endpoint is exactly the paper host over https."""
    u = urlparse(base_url)
    if u.scheme != "https" or u.hostname != PAPER_HOST or u.port not in (None, 443):
        raise PaperGuardError(
            f"Refusing to run: broker endpoint must be https://{PAPER_HOST}, got {base_url!r}")
    return base_url.rstrip("/")


def broker_base_url() -> str:
    return assert_paper(os.environ.get("ALPACA_BASE_URL") or f"https://{PAPER_HOST}")


def alpaca_keys():
    kid, sec = os.environ.get("ALPACA_KEY_ID"), os.environ.get("ALPACA_SECRET_KEY")
    if not kid or not sec:
        raise RuntimeError("ALPACA_KEY_ID / ALPACA_SECRET_KEY not set (paper keys only)")
    return kid, sec


def google_settings():
    """Gmail API credentials (OAuth client + refresh token). All three, or the Gmail API is not used."""
    def clean(k):
        return "".join((os.environ.get(k) or "").split()) or None
    return {"client_id": clean("GOOGLE_CLIENT_ID"), "client_secret": clean("GOOGLE_CLIENT_SECRET"),
            "refresh_token": clean("GOOGLE_REFRESH_TOKEN")}


def report_to():
    """Who the evening report and the acknowledgements go to. REPORT_TO (an environment variable, never stored in the
    repo) overrides the default squad address, so the recipient can be swapped without a code change."""
    v = (os.environ.get("REPORT_TO") or "").strip()
    return v if re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", v) else CONTACT


def report_cc():
    """Optional second recipient for the evening report. It rides as a Cc on the same message, so the report reads as
    one report; empty means no Cc. REPORT_CC (an environment variable, never stored in the repo) is validated the same
    way as REPORT_TO, and a bad value is dropped rather than guessed at."""
    if os.environ.get("REPORT_CC_ENABLE") != "1":
        return None             # a Cc is opt-in: the report goes to REPORT_TO alone unless this is switched on
    v = (os.environ.get("REPORT_CC") or "").strip()
    return v if re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", v) else None


def mail_settings():
    return {
        "address": (os.environ.get("MAIL_ADDRESS") or "").strip() or None,   # the system's own mailbox
        # Gmail shows an app password as four groups of four; people paste it as shown. All whitespace goes, here only.
        "password": "".join((os.environ.get("MAIL_PASSWORD") or "").split()) or None,
        "smtp_host": os.environ.get("SMTP_HOST") or "smtp.gmail.com",
        "smtp_port": int(os.environ.get("SMTP_PORT") or "465"),
        "imap_host": os.environ.get("IMAP_HOST") or "imap.gmail.com",
        "report_to": report_to(),
        "report_cc": report_cc(),
    }
