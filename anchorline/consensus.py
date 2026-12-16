"""Cross-check one catalyst against independent source families, weigh them, then decide.

The scan finds a catalyst in one feed. Before any order, this panel asks the other families what they say about the
same company in the last 72 hours. Each family votes: confirms (+1), silent (0) or contradicts (-1). A vote is worth
the family's base credibility times the trust it has earned from closed trades (so a family that led the system wrong
counts for less next time). The catalyst bar (0.30) and the SEC tone rule are NOT touched: this is a second, separate
gate that can only hold back or veto a trade, never push one through that the bar refused.

Families (the origin family is the one that raised the catalyst; it counts as a confirm and is not fetched again):
  sec    SEC EDGAR filings by that company (what the company told the regulator; the strongest evidence)
  wire   company press-release wires (PR Newswire)
  major  Reuters, AP, Bloomberg, CNBC, MarketWatch, Barron's, WSJ, FT, Forbes (found through Google News)
  yahoo  Yahoo Finance headlines for the ticker
  gnews  other outlets and trade press (found through Google News)
  sa     Seeking Alpha headlines for the ticker
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from . import net
from .budget import OutOfTime
from .db import now_iso
from .signals import normalize_name, score_sec, score_text

# id -> (display name, base credibility)
FAMILIES = {
    "sec":   ("SEC EDGAR filings", 1.0),
    "wire":  ("PR Newswire (company press releases)", 0.8),
    "major": ("Reuters, AP, Bloomberg, CNBC and other major outlets", 0.9),
    "yahoo": ("Yahoo Finance", 0.6),
    "gnews": ("Other outlets and trade press (Google News)", 0.5),
    "sa":    ("Seeking Alpha", 0.5),
}
FEED_FAMILIES = ("sec", "yahoo", "gnews", "sa")          # fetched per company; major + gnews share one request
MIN_FAMILIES = 5            # how many of the six must have answered, or the trade waits
MIN_AGREEMENT = 0.35        # weighted share of the panel that must actively confirm
VETO_WEIGHT = 0.8           # contradicting weight that refuses the trade for good: one wire/major outlet/filing,
                            # or two lesser families together
LOOKBACK = timedelta(hours=72)
RECHECK = timedelta(minutes=20)
STANCE_AT = 0.20            # summed lexicon score a family needs before it counts as confirming/contradicting
MAJOR = ("reuters", "associated press", "ap news", "bloomberg", "cnbc", "marketwatch", "barron's", "barrons",
         "the wall street journal", "wsj", "financial times", "forbes", "fortune", "the new york times")
SEC_CONFIRM = {"1.01", "2.02", "7.01", "8.01"}
SEC_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=8-K&count=10&output=atom"
YAHOO_URL = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={sym}&region=US&lang=en-US"
GNEWS_URL = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
SA_URL = "https://seekingalpha.com/api/sa/combined/{sym}.xml"


def seed(db):
    """Each family gets a row in `sources` so its trust is learned and shown like any other source."""
    for fid, (name, _) in FAMILIES.items():
        if fid == "wire":
            continue                  # the wires are the PR Newswire feeds that already have their own rows
        db.x("INSERT OR IGNORE INTO sources(id,name,kind,url,status,status_reason,status_at) VALUES(?,?,?,?,?,?,?)",
             ("cx_" + fid, name + " (cross-check)", "cx", "per-company lookup", "followed",
              "asked about every candidate before an order", now_iso()))


def _trust(db, fid):
    row = db.one("SELECT wins, losses FROM sources WHERE id=?", ("cx_" + fid,))
    if not row:
        return 0.5
    return row["wins"] / (row["wins"] + row["losses"])


def _factor(trust):
    return max(0.5, min(1.5, trust / 0.5))


def store(db, news_id, result, now_text):
    """Keep every vote (who, what stance, the item, whether its link opens) so it can be shown and learned from."""
    db.x("DELETE FROM evidence WHERE news_id=?", (news_id,))
    for f, v in result["votes"].items():
        ev = v.get("ev") or {}
        db.x("INSERT INTO evidence(news_id,family,stance,weight,answered,origin,title,url,published_at,outlet,"
             "link_ok,link_note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
             (news_id, f, v["stance"], v.get("weight"), int(v["answered"]), int(f == result["origin"]),
              ev.get("title"), ev.get("url"), ev["published"].isoformat(timespec="seconds") if ev else None,
              ev.get("outlet"), None if "link_ok" not in ev else int(ev["link_ok"]), ev.get("link_note")))
    db.x("UPDATE news SET cx_state=?,cx_agree=?,cx_note=?,cx_at=? WHERE id=?",
         (result["state"], result["agree"], result["note"], now_text, news_id))


class Panel:
    def __init__(self, http, resolver):
        self.http, self.resolver = http, resolver
        self.names = {}
        for nm, t in resolver.by_name.items():
            self.names.setdefault(t, []).append(nm)
        self.ciks = {t: c for c, t in resolver.by_cik.items()}

    # ---- fetching ----
    def _fetch(self, url):
        status, _, _, body = self.http.get(url, max_bytes=600_000)
        if status == 0 and body == net.BUDGET_MSG:
            raise OutOfTime()
        if status != 200:
            return None
        items = net.parse_feed(body)
        return items

    def _relevant(self, sym, text):
        if re.search(r"(?<![A-Za-z])" + re.escape(sym) + r"(?![A-Za-z])", text):
            return True
        norm = normalize_name(text)
        return any(n in norm for n in self.names.get(sym, ()))

    # ---- one family's vote ----
    def _news_vote(self, sym, items, now, major_only=None):
        """items from a headline feed -> (stance, evidence item). major_only True/False splits Google News."""
        best, total = None, 0.0
        for it in items:
            pub = it["published"]
            if not pub or pub > now or now - pub > LOOKBACK or not it["url"]:
                continue
            title, outlet = it["title"], ""
            if major_only is not None and " - " in title:
                title, outlet = title.rsplit(" - ", 1)
                if (outlet.strip().lower() in MAJOR) != major_only:
                    continue
            elif major_only is not None:
                if major_only:
                    continue
            text = title + ". " + it.get("summary", "")[:400]
            if not self._relevant(sym, title):
                continue
            raw, labels = score_text(text)
            if not labels:
                continue
            total += raw
            if best is None or abs(raw) > abs(best[0]):
                best = (raw, {"title": title.strip(), "url": it["url"], "published": pub, "outlet": outlet.strip(),
                              "labels": labels})
        if best is None or abs(total) < STANCE_AT:
            return 0, None
        return (1 if total > 0 else -1), best[1]

    def _sec_vote(self, items, origin_pub, now):
        confirm, bad = None, None
        for it in items:
            pub = it["published"]
            if not pub or pub > now or now - pub > LOOKBACK:
                continue
            text = it.get("summary", "") + " " + it["title"]
            raw, labels = score_sec(text)
            codes = set(re.findall(r"Item\s+(\d\.\d{2})", text))
            ev = {"title": it["title"], "url": it["url"], "published": pub, "outlet": "SEC EDGAR",
                  "labels": labels or ["8-K filed"]}
            if raw < 0 and bad is None:
                bad = ev
            elif codes & SEC_CONFIRM and confirm is None:
                confirm = ev
        if bad:
            return -1, bad
        if confirm:
            return 1, confirm
        return 0, None

    # ---- the decision ----
    def evaluate(self, db, n, now):
        """n is a news row (long, above the bar). Returns {state: pass|veto|wait, note, agree, votes}."""
        sym = n["symbol"]
        src = db.one("SELECT kind FROM sources WHERE id=?", (n["source_id"],))
        origin = "sec" if src and src["kind"] == "sec" else "wire"
        origin_pub = datetime.fromisoformat(n["published_at"])
        urls = {"yahoo": YAHOO_URL.format(sym=quote(sym)),
                "gnews": GNEWS_URL.format(q=quote(f"{sym} stock when:3d")),
                "sa": SA_URL.format(sym=quote(sym))}
        if sym in self.ciks and origin != "sec":
            urls["sec"] = SEC_URL.format(cik=self.ciks[sym])
        with ThreadPoolExecutor(max_workers=4) as pool:
            got = dict(zip(urls, pool.map(self._fetch, urls.values())))
        votes = {origin: {"stance": 1, "ev": {"title": n["title"], "url": n["url"], "published": origin_pub,
                                              "outlet": FAMILIES[origin][0], "labels": ["raised the catalyst"]},
                          "answered": True}}
        for fid, items in got.items():
            if items is None:
                votes[fid] = {"stance": 0, "ev": None, "answered": False}
                continue
            if fid == "sec":
                st, ev = self._sec_vote(items, origin_pub, now)
                votes[fid] = {"stance": st, "ev": ev, "answered": True}
            elif fid == "gnews":
                st, ev = self._news_vote(sym, items, now, major_only=False)
                votes["gnews"] = {"stance": st, "ev": ev, "answered": True}
                st2, ev2 = self._news_vote(sym, items, now, major_only=True)
                votes["major"] = {"stance": st2, "ev": ev2, "answered": True}
            else:
                st, ev = self._news_vote(sym, items, now)
                votes[fid] = {"stance": st, "ev": ev, "answered": True}
        for fid in FAMILIES:                       # families that could not be asked (no CIK for SEC, feed down)
            votes.setdefault(fid, {"stance": 0, "ev": None, "answered": False})
        answered = [f for f, v in votes.items() if v["answered"]]
        conf = contra = total = 0.0
        for f in answered:
            w = FAMILIES[f][1] * (1.0 if f == origin else _factor(_trust(db, f)))
            votes[f]["weight"] = round(w, 3)
            total += w
            if votes[f]["stance"] > 0:
                conf += w
            elif votes[f]["stance"] < 0:
                contra += w
        agree = (conf - contra) / total if total else 0.0
        if votes["sec"]["stance"] < 0 or contra >= VETO_WEIGHT:
            state = "veto"
        elif len(answered) < MIN_FAMILIES:
            state = "wait"
        elif agree >= MIN_AGREEMENT:
            state = "pass"
        else:
            state = "wait"
        return {"state": state, "agree": round(agree, 3), "answered": len(answered), "votes": votes,
                "origin": origin, "note": self._note(state, votes, origin, agree, len(answered))}

    @staticmethod
    def _note(state, votes, origin, agree, answered):
        def names(stance):
            return [FAMILIES[f][0].split(" (")[0] for f, v in votes.items() if v["answered"] and v["stance"] == stance]
        down = [FAMILIES[f][0].split(" (")[0] for f, v in votes.items() if not v["answered"]]
        parts = [f"{answered} of {len(FAMILIES)} source families answered"
                 + (f" ({'; '.join(down)} did not)" if down else "")]
        parts.append("confirm: " + (", ".join(names(1)) or "none"))
        parts.append("silent: " + (", ".join(names(0)) or "none"))
        parts.append("contradict: " + (", ".join(names(-1)) or "none"))
        verdict = {"pass": f"agreement {agree:.2f} meets the {MIN_AGREEMENT:.2f} needed",
                   "wait": f"agreement {agree:.2f} is below the {MIN_AGREEMENT:.2f} needed or fewer than "
                           f"{MIN_FAMILIES} families answered, so it waits for more corroboration",
                   "veto": "a credible source contradicts it, so it is refused"}[state]
        return "; ".join(parts) + f". Weighted {verdict}."

    # ---- links: only an item that opens logged out is ever shown ----
    def verify_links(self, votes, origin):
        for f, v in votes.items():
            ev = v.get("ev")
            if v["stance"] > 0 and ev and f != origin:
                if "link_ok" not in ev:
                    ev["link_ok"], ev["link_note"] = net.verify_link(self.http, ev["url"])


def summary(result):
    """The written, checkable cross-check for the trade's reason."""
    bits = []
    for f, v in result["votes"].items():
        if v["stance"] <= 0 or not v.get("ev"):
            continue
        ev = v["ev"]
        when = ev["published"].strftime("%d %b %H:%MZ")
        label = "; ".join(ev["labels"][:2])
        link = f" {ev['url']}" if ev.get("link_ok", f == result["origin"]) else " (link not shown: does not open logged out)"
        outlet = f" [{ev['outlet']}]" if ev.get("outlet") and f != result["origin"] else ""
        bits.append(f"{FAMILIES[f][0].split(' (')[0]}{outlet}: \"{ev['title'][:110]}\" ({label}, {when}){link}")
    return f"Cross-check: {result['note']} Evidence: " + " | ".join(bits)


def learn(db, news_id, pnl_pct):
    """After a trade closes: each family that confirmed gains or loses trust with the result; each that
    contradicted gains trust when the trade lost and loses it when the trade won."""
    from . import sources
    for r in db.q("SELECT family, stance FROM evidence WHERE news_id=? AND stance!=0 AND origin=0", (news_id,)):
        if not db.one("SELECT 1 x FROM sources WHERE id=?", ("cx_" + r["family"],)):
            continue
        sources.record_outcome(db, "cx_" + r["family"], pnl_pct if r["stance"] > 0 else -pnl_pct)
