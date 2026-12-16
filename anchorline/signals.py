"""Turn a news item into (symbol, direction, score, written rationale)."""
import json
import re

from . import config

# (regex, weight, label). Positive weights = bullish catalyst for the named company.
LEXICON = [
    (r"rais(?:es|ed|ing) (?:its |full[- ]year |fiscal[- ]year |annual |the )*(?:guidance|outlook|forecast)", 0.55, "raised guidance"),
    (r"(?:increas|rais|boost)(?:es|ed|ing) (?:\w+ ){0,3}(?:guidance|outlook)", 0.45, "raised outlook"),
    (r"(?:fda|u\.s\. food and drug administration)[^.]{0,60}(?:approv|clear)", 0.55, "FDA approval/clearance"),
    (r"(?:receives?|granted|secures?) (?:fda )?(?:approval|clearance|breakthrough)", 0.5, "regulatory approval"),
    (r"met (?:the |its )?primary endpoint|positive topline|positive (?:phase|results)", 0.5, "positive trial result"),
    (r"to be acquired|definitive (?:merger )?agreement to be acquired|agrees to be (?:acquired|bought)", 0.65, "takeover target"),
    (r"(?:per share|premium)[^.]{0,80}(?:all[- ]cash|cash transaction)|all[- ]cash transaction", 0.4, "cash buyout"),
    (r"record (?:quarterly |annual |full[- ]year |fiscal )?(?:revenue|sales|earnings|results|quarter|bookings)", 0.4, "record results"),
    (r"(?:beats?|exceeds?|tops?|surpass(?:es|ed)) (?:\w+ ){0,3}(?:expectations|estimates|consensus)", 0.45, "beat expectations"),
    (r"(?:awarded|wins?|secures?|selected for)[^.]{0,60}(?:contract|order|award)", 0.4, "contract win"),
    (r"(?:share|stock) (?:repurchase|buyback)|repurchase program|authoriz\w+ (?:a )?(?:new )?buyback", 0.35, "buyback"),
    (r"(?:special|increased|raises?|raised|initiates?) (?:\w+ )?dividend|dividend increase", 0.3, "dividend boost"),
    (r"upgrade[sd]? (?:to|from)|upgraded", 0.3, "analyst upgrade"),
    (r"strategic (?:partnership|collaboration|agreement)", 0.2, "partnership"),
    (r"launch(?:es|ed)? (?:of )?(?:a )?new", 0.1, "product launch"),
    (r"(?:lower|cut|reduc|withdraw|suspend)(?:s|ed|ing)? (?:its |full[- ]year |fiscal[- ]year |the )*(?:guidance|outlook|forecast)", -0.7, "cut guidance"),
    (r"(?:misses|missed|falls? short of|below) (?:\w+ ){0,3}(?:expectations|estimates|consensus)", -0.5, "missed expectations"),
    (r"going concern", -0.8, "going concern"),
    (r"chapter 11|bankruptcy|insolven", -1.0, "bankruptcy"),
    (r"subpoena|sec investigation|class action|securities fraud|under investigation|lawsuit", -0.4, "legal/regulatory risk"),
    (r"recall", -0.35, "recall"),
    (r"(?:public|registered direct|secondary) offering|proposed offering of|at[- ]the[- ]market offering", -0.4, "dilutive offering"),
    (r"downgrade[sd]?", -0.3, "analyst downgrade"),
    (r"delist|non-?compliance with (?:nasdaq|nyse)|minimum bid", -0.7, "delisting risk"),
    (r"restructuring|layoffs?|workforce reduction", -0.2, "restructuring"),
    (r"(?:ceo|cfo|chief executive|chief financial)[^.]{0,30}(?:resign|steps down|departure)", -0.25, "executive exit"),
]
COMPILED = [(re.compile(p, re.I), w, lab) for p, w, lab in LEXICON]

# SEC 8-K item codes -> (weight, label). The feed lists item numbers but not tone.
SEC_ITEMS = {
    "1.01": (0.30, "8-K Item 1.01 material agreement"),
    "2.02": (0.20, "8-K Item 2.02 results of operations"),
    "1.02": (-0.4, "8-K Item 1.02 termination of agreement"),
    "1.03": (-1.0, "8-K Item 1.03 bankruptcy"),
    "3.01": (-0.7, "8-K Item 3.01 delisting notice"),
    "4.02": (-0.8, "8-K Item 4.02 non-reliance on financials"),
    "2.05": (-0.2, "8-K Item 2.05 exit costs"),
    "5.02": (-0.1, "8-K Item 5.02 officer change"),
    "8.01": (0.1, "8-K Item 8.01 other events"),
}

EXCH = r"(?:NASDAQ|Nasdaq|NYSE(?: American| Arca)?|AMEX|NYSE MKT)"
TICKER_PATTERNS = [
    re.compile(r"\(\s*(?:" + EXCH + r")(?: (?:Global|Capital) (?:Select )?Market)?\s*[:\-]\s*([A-Z]{1,5}(?:\.[A-Z])?)\s*\)"),
    re.compile(r"\b(?:" + EXCH + r")\s*[:]\s*([A-Z]{1,5}(?:\.[A-Z])?)\b"),
]
SUFFIX = re.compile(r"[,.]?\s+(?:inc|incorporated|corp|corporation|co|company|ltd|limited|plc|holdings?|group|n\.v|s\.a|lp|llc)\.?$", re.I)


def normalize_name(n):
    n = n.strip().lower()
    for _ in range(3):
        n = SUFFIX.sub("", n)
    return re.sub(r"[^a-z0-9 ]", "", n).strip()


class TickerResolver:
    """Maps CIK and company names to tickers using the SEC's public company list."""

    def __init__(self, http=None, data=None):
        self.by_cik, self.by_name = {}, {}
        if data is None and http is not None:
            s, _, _, body = http.get("https://www.sec.gov/files/company_tickers.json", max_bytes=3_000_000)
            data = json.loads(body) if s == 200 else {}
        for row in (data or {}).values():
            t = row["ticker"].upper()
            self.by_cik[int(row["cik_str"])] = t
            nm = normalize_name(row["title"])
            if len(nm) >= 5:
                self.by_name.setdefault(nm, t)

    def from_text(self, title, summary=""):
        for p in TICKER_PATTERNS:
            m = p.search(title) or p.search(summary)
            if m:
                return m.group(1).replace(".", "-")
        return None

    def from_sec_title(self, title):
        m = re.search(r"\((\d{10})\)", title)
        if m:
            return self.by_cik.get(int(m.group(1)))
        return None

    def from_company_name(self, title):
        """Headline begins with, or clearly names, a listed company (strict, to limit false hits)."""
        head = re.split(r"\s+(?:-|–|:|to|announces?|reports?|raises?|wins?|beats?)\s", title, maxsplit=1)[0]
        nm = normalize_name(head)
        return self.by_name.get(nm)


ACQUIRER = re.compile(r"\b(?:to acquire|acquires|acquiring|agrees? to (?:acquire|buy)|to buy|makes? (?:an? )?(?:\$[\d.,]+ ?\w* )?"
                      r"(?:takeover )?(?:offer|bid) for|to take private|completes? (?:its )?acquisition of)\b", re.I)
TARGET = re.compile(r"to be (?:acquired|bought|taken private)|acquired by|agrees? to be|buyout of (?:the )?company|"
                    r"merger agreement with", re.I)
BUYER_BLIND = {"takeover target", "cash buyout"}      # good news for the company being bought, not the buyer


def score_text(text):
    """Return (raw_score in [-1,1], [labels]) from the lexicon."""
    raw, labels = 0.0, []
    seen = set()
    buyer = bool(ACQUIRER.search(text)) and not TARGET.search(text)
    for rx, w, lab in COMPILED:
        if lab in seen or (buyer and lab in BUYER_BLIND):
            continue
        if rx.search(text):
            raw += w
            labels.append(f"{lab} ({w:+.2f})")
            seen.add(lab)
    return max(-1.0, min(1.0, raw)), labels


def score_sec(summary):
    raw, labels = 0.0, []
    for code in re.findall(r"Item\s+(\d\.\d{2})", summary):
        if code in SEC_ITEMS:
            w, lab = SEC_ITEMS[code]
            raw += w
            labels.append(f"{lab} ({w:+.2f})")
    return max(-1.0, min(1.0, raw)), labels


def common_stock_only(sym):
    """Drop warrants, units, rights and preferreds: they are not what the pilot should trade."""
    if not sym or "-" in sym:
        return None
    if len(sym) == 5 and sym[-1] in "WRUP":      # warrants, rights, units, preferreds (e.g. FULTP)
        return None
    return sym


# Headline words that mean the article body is worth reading for tone (earnings, deals, approvals...).
# This only decides which pages to OPEN. Direction and score still come from the lexicon on the text.
TRIGGER = re.compile(r"results|earnings|quarter|guidance|outlook|dividend|acqui|merger|buyout|take[- ]private|"
                     r"contract|award|approv|clearance|upgrade|buyback|repurchase|trial|endpoint|partnership|"
                     r"collaborat|agreement|record", re.I)


def worth_opening(source_kind, item):
    """Cheap pre-check: is this item likely to carry a real catalyst worth fetching the body for?"""
    if source_kind == "sec":
        if item["title"].startswith("6-K"):
            return True                      # 6-Ks carry no item codes; the press release inside tells the story
        codes = re.findall(r"Item\s+(\d\.\d{2})", item.get("summary", ""))
        return any(c in ("1.01", "2.02", "7.01", "8.01", "5.02") for c in codes)
    raw, labels = score_text(item["title"] + ". " + item.get("summary", "")[:600])
    return bool(labels) or bool(TRIGGER.search(item["title"]))


def plain(html):
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", html or "")
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)


def sec_doc_url(index_html, index_url):
    """From an EDGAR filing index page, the first exhibit/main document worth reading."""
    links = re.findall(r'href="(/Archives/edgar/data/[^"]+\.htm)"', index_html)
    links = [l for l in links if "-index" not in l]
    pref = [l for l in links if re.search(r"ex-?99|ex99|press|release", l, re.I)] or links
    return ("https://www.sec.gov" + pref[0]) if pref else None


def assess_body(source_kind, item, resolver, trust, body):
    """Like assess(), but with the opened article/exhibit text as evidence of tone and ticker."""
    title, summary = item["title"], item.get("summary", "")
    text = plain(body)[:4000]
    if source_kind == "sec":
        sym = resolver.from_sec_title(title)
        raw1, lab1 = score_sec(summary + " " + title)
        raw2, lab2 = score_text(text)
        raw, labels = raw1 + raw2, lab1 + lab2
    else:
        sym = (resolver.from_text(title, summary) or resolver.from_text(text[:3000])
               or resolver.from_company_name(title))
        raw, labels = score_text(title + ". " + summary[:600] + " " + text[:3000])
    sym = common_stock_only(sym)
    if not sym or not labels:
        return None
    raw = max(-1.0, min(1.0, raw))
    if source_kind == "sec" and raw > 0 and raw2 <= 0:
        return None          # tone rule: a filing may not go long on its item code alone
    conviction = max(-1.0, min(1.0, raw * (trust / 0.5)))
    direction = "long" if conviction > 0 else "avoid"
    tone = " Tone confirmed by the filing's own text." if source_kind == "sec" and direction == "long" else ""
    return {"symbol": sym, "raw": raw, "score": conviction, "direction": direction,
            "rationale": (f"{direction.upper()} {sym}: {'; '.join(labels)}. Source trust {trust:.2f} -> "
                          f"conviction {conviction:+.2f}.{tone} Headline: {title}")}


def assess(source_kind, item, resolver, trust):
    """Full assessment of one feed item. Returns dict or None if no tradable ticker/signal."""
    title, summary = item["title"], item.get("summary", "")
    if source_kind == "sec":
        sym = resolver.from_sec_title(title)
        raw, labels = score_sec(summary + " " + title)
    else:
        sym = resolver.from_text(title, summary) or resolver.from_company_name(title)
        raw, labels = score_text(title + ". " + summary[:600])
    sym = common_stock_only(sym)
    if not sym or not labels:
        return None
    if source_kind == "sec" and raw > 0:
        return None          # tone rule: an SEC item code alone never makes a long; the filing text must confirm
    # trust 0.5 is neutral; a distrusted source scales conviction down, a trusted one up.
    conviction = max(-1.0, min(1.0, raw * (trust / 0.5)))
    direction = "long" if conviction > 0 else "avoid"
    rationale = (f"{direction.upper()} {sym}: {'; '.join(labels)}. Source trust {trust:.2f} "
                 f"-> conviction {conviction:+.2f}. Headline: {title}")
    return {"symbol": sym, "raw": raw, "score": conviction, "direction": direction,
            "rationale": rationale}
