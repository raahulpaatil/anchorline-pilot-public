"""US equity trading calendar and Eastern-time helpers."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")

# NYSE full-day holidays 2026-2027 (early closes are ignored: close is treated as 16:00,
# exits run at 15:45 so a 13:00 early close on 24 Dec 2026 is handled by NO_LATE_ENTRY below).
HOLIDAYS = {
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
}
EARLY_CLOSE = {date(2026, 11, 27), date(2026, 12, 24)}

OPEN = time(9, 30)
CLOSE = time(16, 0)


def now_et() -> datetime:
    return datetime.now(ET)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in HOLIDAYS


def next_trading_day(d: date) -> date:
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def prev_trading_day(d: date) -> date:
    d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def trading_days_elapsed(entry: date, today: date) -> int:
    """Trading days since entry. Entry day is 0, so a Friday entry is 1 on Monday."""
    if today <= entry:
        return 0
    n, d = 0, entry
    while d < today:
        d = next_trading_day(d)
        n += 1
    return n


def market_open_dt(d: date) -> datetime:
    return datetime.combine(d, OPEN, ET)


def market_close_dt(d: date) -> datetime:
    return datetime.combine(d, time(13, 0) if d in EARLY_CLOSE else CLOSE, ET)


def in_session(ts: datetime) -> bool:
    ts = ts.astimezone(ET)
    return is_trading_day(ts.date()) and market_open_dt(ts.date()) <= ts < market_close_dt(ts.date())


def to_ist_str(ts: datetime) -> str:
    return ts.astimezone(IST).strftime("%Y-%m-%d %H:%M IST")
