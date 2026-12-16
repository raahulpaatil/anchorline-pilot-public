"""Source selection (which feeds to follow) and trust (how far to believe each)."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import net
from .db import now_iso
from .signals import assess, worth_opening

# Candidate pool. The system probes every one, follows the healthy and useful ones,
# drops the rest with a recorded reason, and re-probes dropped ones for health daily.
CANDIDATES = [
    ("sec_8k", "SEC EDGAR current 8-K filings", "sec",
     "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom"),
    ("prn_all", "PR Newswire: all news releases", "pr",
     "https://www.prnewswire.com/rss/news-releases-list.rss"),
    ("prn_earnings", "PR Newswire: earnings", "pr",
     "https://www.prnewswire.com/rss/financial-services-latest-news/earnings-list.rss"),
    ("sec_6k", "SEC EDGAR current 6-K filings (foreign issuers)", "sec",
     "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=6-K&count=100&output=atom"),
    ("prn_dividends", "PR Newswire: dividends", "pr",
     "https://www.prnewswire.com/rss/financial-services-latest-news/dividends-list.rss"),
    ("prn_mna", "PR Newswire: mergers and acquisitions", "pr",
     "https://www.prnewswire.com/rss/financial-services-latest-news/mergers-and-acquisitions-list.rss"),
    ("prn_contracts", "PR Newswire: contracts", "pr",
     "https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/contracts-list.rss"),
    ("prn_fda", "PR Newswire: FDA approvals", "pr",
     "https://www.prnewswire.com/rss/health-latest-news/fda-approval-list.rss"),
    ("prn_health", "PR Newswire: health and biotech", "pr",
     "https://www.prnewswire.com/rss/health-latest-news/health-latest-news-list.rss"),
    ("prn_finance", "PR Newswire: financial services", "pr",
     "https://www.prnewswire.com/rss/financial-services-latest-news/financial-services-latest-news-list.rss"),
    ("prn_tech", "PR Newswire: technology", "pr",
     "https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss"),
    ("prn_energy", "PR Newswire: energy", "pr",
     "https://www.prnewswire.com/rss/energy-latest-news/energy-latest-news-list.rss"),
    ("prn_industry", "PR Newswire: industry and manufacturing", "pr",
     "https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/heavy-industry-manufacturing-latest-news-list.rss"),
    ("prn_auto", "PR Newswire: automotive", "pr",
     "https://www.prnewswire.com/rss/automotive-transportation-latest-news/automotive-transportation-latest-news-list.rss"),
    ("prn_retail", "PR Newswire: consumer and retail", "pr",
     "https://www.prnewswire.com/rss/consumer-products-retail-latest-news/consumer-products-retail-latest-news-list.rss"),
    ("prn_telecom", "PR Newswire: telecommunications", "pr",
     "https://www.prnewswire.com/rss/telecommunications-latest-news/telecommunications-latest-news-list.rss"),
    ("prn_pharma", "PR Newswire: pharmaceuticals", "pr",
     "https://www.prnewswire.com/rss/health-latest-news/medical-pharmaceuticals-list.rss"),
    ("prn_devices", "PR Newswire: medical devices", "pr",
     "https://www.prnewswire.com/rss/health-latest-news/medical-equipment-list.rss"),
    ("prn_software", "PR Newswire: software", "pr",
     "https://www.prnewswire.com/rss/technology-latest-news/computer-software-list.rss"),
    ("prn_oil", "PR Newswire: oil and gas", "pr",
     "https://www.prnewswire.com/rss/energy-latest-news/oil-energy-list.rss"),
    ("prn_utilities", "PR Newswire: utilities", "pr",
     "https://www.prnewswire.com/rss/energy-latest-news/utilities-list.rss"),
    ("prn_banking", "PR Newswire: banking", "pr",
     "https://www.prnewswire.com/rss/financial-services-latest-news/banking-financial-services-list.rss"),
    ("prn_aero", "PR Newswire: aerospace and defense", "pr",
     "https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/aerospace-defense-list.rss"),
    ("prn_analyst", "PR Newswire: analyst recommendations", "pr",
     "https://www.prnewswire.com/rss/financial-services-latest-news/analyst-recommendations-list.rss"),
]
# Probed on 2026-12-16 and rejected, so they are not in the pool: Business Wire and GlobeNewswire feeds
# (empty / HTTP 403), MarketWatch and CNBC (no company tickers), MarketBeat and Benzinga (article links
# return HTTP 403 logged out, so the evidence link would not open).
MAX_FOLLOWED = 24
PROBE_WORKERS = 12
REPROBE_AFTER = timedelta(minutes=60)   # a source dropped for being unreachable/empty is retried hourly
DROP_TRUST_BELOW = 0.35
DROP_MIN_TRADES = 4
MIN_TICKER_YIELD = 0.04


def trust_of(src):
    return src["wins"] / (src["wins"] + src["losses"])


def seed(db):
    for sid, name, kind, url in CANDIDATES:
        db.x("INSERT OR IGNORE INTO sources(id,name,kind,url,status,status_reason,status_at) "
             "VALUES(?,?,?,?,?,?,?)", (sid, name, kind, url, "candidate", "not yet probed", now_iso()))


def _log(db, sid, event, detail, trust=None):
    db.x("INSERT INTO source_log(at,source_id,event,detail,trust) VALUES(?,?,?,?,?)",
         (now_iso(), sid, event, detail, trust))


def _set_status(db, src, status, reason):
    if src["status"] != status or src["status_reason"] != reason:
        db.x("UPDATE sources SET status=?,status_reason=?,status_at=? WHERE id=?",
             (status, reason, now_iso(), src["id"]))
        _log(db, src["id"], status, reason, trust_of(src))


SEC_PAGES = 4          # EDGAR returns at most 100 filings per page; 3 pages is about 25 hours of 8-Ks


def fetch_items(http, src):
    status, _, ctype, body = http.get(src["url"])
    if status == 0 and body == net.BUDGET_MSG:
        return None, "budget"
    if status != 200:
        return None, f"HTTP {status}" if status else "unreachable"
    items = net.parse_feed(body)
    if src["kind"] == "sec":              # page back so a busy filing hour is never cut off
        for page in range(1, SEC_PAGES):
            s, _, _, b = http.get(f"{src['url']}&start={page * 100}", max_bytes=3_000_000)
            more = net.parse_feed(b) if s == 200 else []
            if not more:
                break
            items += more
    return items, None


def refresh(db, http, resolver, now=None):
    """Probe every candidate; decide followed/dropped. Returns {source_id: [items]} for followed."""
    now = now or datetime.now(timezone.utc)
    seed(db)
    probed = []
    todo = []
    for src in db.q("SELECT * FROM sources WHERE kind != 'cx'"):      # cross-check families are asked per company
        if src["status"] == "dropped" and src["status_reason"].startswith(("fetch failed", "empty")):
            try:
                if now - datetime.fromisoformat(src["status_at"]) < REPROBE_AFTER:
                    continue        # unreachable a moment ago: do not hammer it every scan
            except ValueError:
                pass
        todo.append(src)
    # All feeds are fetched at once (network only; the database is touched afterwards, on this thread), so a full
    # probe of ~26 sources takes about as long as the slowest one, which is what fits a 60-second serverless call.
    with ThreadPoolExecutor(max_workers=PROBE_WORKERS) as pool:
        fetched = list(pool.map(lambda sr: fetch_items(http, sr), todo))
    for src, (items, err) in zip(todo, fetched):
        if err == "budget":
            continue                # out of time, not a bad source: leave its status as it was
        if err:
            _set_status(db, src, "dropped", f"fetch failed: {err}")
            continue
        usable = [i for i in items if i["url"] and i["title"]]
        if not usable:
            _set_status(db, src, "dropped", "empty or unparseable feed")
            continue
        newest = max((i["published"] for i in usable if i["published"]), default=None)
        if newest and now - newest > timedelta(hours=72):
            _set_status(db, src, "dropped", f"stale: newest item {newest:%Y-%m-%d %H:%M}Z")
            continue
        trust = trust_of(src)
        yielded = sum(1 for i in usable
                      if assess(src["kind"], i, resolver, trust) or worth_opening(src["kind"], i))
        yld = yielded / len(usable)
        db.x("UPDATE sources SET last_ok_at=?,last_items=? WHERE id=?", (now_iso(), len(usable), src["id"]))
        if src["trades_n"] >= DROP_MIN_TRADES and trust < DROP_TRUST_BELOW:
            _set_status(db, src, "dropped",
                        f"trust fell to {trust:.2f} after {src['trades_n']} closed trades")
            continue
        if yld < MIN_TICKER_YIELD:
            _set_status(db, src, "dropped", f"only {yld:.0%} of items give a tradable signal")
            continue
        probed.append((trust * (0.5 + yld), src, usable, yld))
    probed.sort(key=lambda t: -t[0])
    out = {}
    for rank, (_, src, usable, yld) in enumerate(probed):
        if rank < MAX_FOLLOWED:
            _set_status(db, src, "followed",
                        f"healthy, {len(usable)} items, {yld:.0%} give a signal, trust {trust_of(src):.2f}")
            out[src["id"]] = (src, usable)
        else:
            _set_status(db, src, "dropped", f"ranked {rank + 1} of {len(probed)}; follow limit is {MAX_FOLLOWED}")
    return out


def item_id(url):
    return hashlib.sha1(url.encode()).hexdigest()[:16]


def record_outcome(db, source_id, pnl_pct):
    """Learning step after a trade closes. A losing trade lowers the source's trust."""
    src = db.one("SELECT * FROM sources WHERE id=?", (source_id,))
    if not src:
        return None
    before = trust_of(src)
    w, l = src["wins"], src["losses"]
    if pnl_pct > 0.10:
        w += min(1.0, pnl_pct / 2.0)
    elif pnl_pct < -0.10:
        l += max(0.5, min(1.5, abs(pnl_pct) / 1.5))   # led the system wrong: always costs trust
    else:
        w += 0.1
        l += 0.15                                      # went nowhere: slight penalty
    db.x("UPDATE sources SET wins=?,losses=?,trades_n=trades_n+1 WHERE id=?", (w, l, source_id))
    after = w / (w + l)
    _log(db, source_id, "outcome", f"closed trade {pnl_pct:+.2f}% -> trust {before:.3f} to {after:.3f}", after)
    return before, after
