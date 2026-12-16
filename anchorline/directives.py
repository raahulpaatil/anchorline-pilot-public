"""Karthik's change-of-conditions emails: exact-sender check, parsing, and the effective rule set."""
import json
import re
from email.utils import parseaddr

from . import config
from .db import now_iso

NUM = r"(\d+(?:\.\d+)?)"
LOCKED = {"min_signal_score"}      # the catalyst bar is set by the owner only, never by an email


def sender_is_karthik(from_header, auth_results=""):
    """Exact address match only: no display-name trust, no look-alike domains.
    If the receiving server recorded a failed SPF/DKIM/DMARC check, reject as spoofed."""
    addr = parseaddr(from_header or "")[1].strip().lower()
    if addr != config.KARTHIK_ADDRESS.lower():
        return False, f"sender is not the authorised address {config.KARTHIK_ADDRESS}"   # never echo the stranger's address
    ar = (auth_results or "").lower()
    for bad in ("spf=fail", "dkim=fail", "dmarc=fail"):
        if bad in ar:
            return False, f"authentication failed ({bad})"
    verdicts = [t for t in ("spf=pass", "dkim=pass", "dmarc=pass") if t in ar]
    if verdicts:
        return True, "exact sender match; receiving server says " + " ".join(verdicts)
    return True, "exact sender match; no authentication verdict on the message, so the address match alone was used"


def parse(body):
    """Free-text email -> (changes dict, notes list). Unrecognised instructions go in notes
    so the next report can say honestly what was and was not understood."""
    changes, notes = {}, []
    text = re.sub(r"\r", "", body or "")
    text = text.split("\n>")[0]                       # ignore quoted replies
    for sent in [s.strip() for s in re.split(r"\.(?!\d)|[\n;]+", text) if s.strip()]:
        low = sent.lower()
        hit = False
        negated = re.search(r"\b(do not|don't|dont|never|not)\s+(pause|halt|suspend|stop)\b", low)
        one_name = re.search(r"\b(trading|buying)\s+(in|on|of)\s+[A-Z]{1,5}\b", sent)   # "stop trading in TSLA"
        if negated and re.search(r"\b(trading|buying)", low):
            hit = True                                    # "do not pause trading": nothing to change
        elif re.search(r"\b(pause|halt|suspend|stop)\b.*\b(trading|buying|new (trades|entries|positions))", low) \
                and not one_name or re.search(r"\bno (new )?(trades|entries|buying)\b", low) and not one_name:
            changes["trading_enabled"] = False; hit = True
        if re.search(r"\b(resume|restart|re-?enable)\b.*\b(trading|buying)", low):
            changes["trading_enabled"] = True; hit = True
        # one figure per clause, so "max 3% per position, size each trade 2%" keeps both
        clauses = re.split(r",|\band\b|\bbut\b", low) if low.count("%") > 1 else [low]
        for cl in clauses:
            m = re.search(NUM + r"\s*%", cl)
            if not m:
                continue
            pct = float(m.group(1))
            if "cash" in cl and re.search(r"(keep|hold|maintain|reserve|at least|minimum|floor)", cl):
                changes["cash_floor_pct"] = pct; hit = True
            elif re.search(r"stop[- ]loss|stop out|cut (?:losses|a loss)", cl):
                changes["stop_loss_pct"] = pct; hit = True
            elif re.search(r"take[- ]profit|profit target|lock in", cl):
                changes["take_profit_pct"] = pct; hit = True
            elif re.search(r"(size|allocate|put) .*(each|per) (trade|position)|each (trade|position) .*(size|be)", cl):
                changes["target_position_pct"] = pct; hit = True
            elif re.search(r"(position|stock|single|name|holding|exposure|portfolio)", cl):
                changes["max_position_pct"] = pct; hit = True
        m = re.search(r"(?:hold|sell|exit|close|keep)[^.\n]{0,40}?(?:within|for|up to|at most|max(?:imum)?(?: of)?)\s*"
                      + NUM + r"\s*(?:trading )?days?", low)
        if m:
            changes["max_hold_trading_days"] = int(float(m.group(1))); hit = True
        m = re.search(r"(?:at most|max(?:imum)?(?: of)?|no more than|only)\s*" + NUM
                      + r"\s*(?:new )?(?:trades|entries|positions)\s*(?:a|per|each)\s*day", low)
        if m:
            changes["max_new_entries_per_day"] = int(float(m.group(1))); hit = True
        if re.search(r"\b(avoid|exclude|do not trade|don't trade|stay out of|no trades? in|blacklist)\b", sent, re.I) \
                or (one_name and not negated and re.search(r"\b(stop|halt|pause|suspend)\b", low)):
            syms = [t for t in re.findall(r"\b[A-Z]{1,5}\b", sent)
                    if t not in {"I", "A", "US", "USD", "AI", "CEO", "FDA", "SEC", "ET", "IST", "OK", "NO", "DO"}]
            if syms:
                changes.setdefault("blocked_symbols_add", []).extend(syms); hit = True
        if not hit and re.search(r"\b(please|must|should|going forward|from now|only|never|always|avoid|no more)\b", low):
            notes.append(sent)
    return changes, notes


def apply_limits(cond):
    """Brief ceilings can be lowered by Karthik but never raised."""
    c = dict(cond)
    c["max_position_pct"] = min(c["max_position_pct"], config.BROKER_CEILINGS["max_position_pct"])
    c["max_hold_trading_days"] = max(0, min(int(c["max_hold_trading_days"]),
                                            config.BROKER_CEILINGS["max_hold_trading_days"]))
    c["target_position_pct"] = min(c["target_position_pct"], c["max_position_pct"])
    c["cash_floor_pct"] = max(c["cash_floor_pct"], config.MIN_CASH_FLOOR_PCT)   # an email can never remove the cash floor
    return c


def effective_conditions(db):
    cond = json.loads(json.dumps(config.DEFAULT_CONDITIONS))
    for d in db.q("SELECT changes FROM directives ORDER BY id"):
        ch = json.loads(d["changes"])
        for k, v in ch.items():
            if k in LOCKED:
                continue
            if k == "blocked_symbols_add":
                cond["blocked_symbols"] = sorted(set(cond["blocked_symbols"]) | set(v))
            else:
                cond[k] = v
    return apply_limits(cond)


def record(db, msg_id, raw, changes, notes):
    db.x("INSERT INTO directives(email_id,at,raw,changes,note) VALUES(?,?,?,?,?)",
         (msg_id, now_iso(), raw, json.dumps(changes), json.dumps(notes)))
