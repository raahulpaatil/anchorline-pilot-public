"""Builds the public JSON the static dashboard reads: one file per view (see write())."""
import json
import os

from . import config, directives, sources



def _curve(db):
    return [{"at": r["at"], "equity": r["equity"], "cash": r["cash"]}
            for r in db.q("SELECT at,equity,cash FROM equity ORDER BY at")]


def _stats(db):
    done = db.q("SELECT symbol,pnl,pnl_pct FROM trades WHERE status='completed'")
    wins = [t for t in done if t["pnl"] > 0]
    eq = db.one("SELECT equity,cash FROM equity ORDER BY at DESC LIMIT 1")
    equity = eq["equity"] if eq else 100000.0
    return {
        "equity": equity, "cash": eq["cash"] if eq else 100000.0,
        "start": 100000.0, "return_pct": (equity / 100000.0 - 1) * 100,
        "completed": len(done), "target": config.TARGET_COMPLETED_TRADES,
        "open": db.one("SELECT COUNT(*) c FROM trades WHERE status IN ('open','pending_exit','pending_entry')")["c"],
        "win_rate": (len(wins) / len(done) * 100) if done else None,
        "best": max(done, key=lambda t: t["pnl"]) if done else None,
        "worst": min(done, key=lambda t: t["pnl"]) if done else None,
        "realised_pnl": sum(t["pnl"] for t in done),
    }


def karthik(db):
    days = [r["day"] for r in db.q("SELECT DISTINCT day FROM runs ORDER BY day")]
    costs = []
    for d in days:
        r = db.one("SELECT COALESCE(SUM(cost_usd),0) c, COUNT(*) n, COALESCE(SUM(api_calls),0) a, "
                   "COALESCE(SUM(duration_s),0) s FROM runs WHERE day=?", (d,))
        costs.append({"day": d, "runs": r["n"], "api_calls": r["a"], "seconds": round(r["s"], 1),
                      "compute_usd": r["c"], "hosting_usd": config.COST["hosting_usd_per_day"],
                      "total_usd": r["c"] + config.COST["hosting_usd_per_day"]})
    srcs = db.q("SELECT * FROM sources ORDER BY status, id")
    for s in srcs:
        s["trust"] = sources.trust_of(s)
    return {
        "stats": _stats(db), "curve": _curve(db),
        "trades": db.q("SELECT * FROM trades ORDER BY id DESC"),
        "sources": srcs,
        "evidence": db.q("SELECT e.news_id,e.family,e.stance,e.weight,e.answered,e.origin,e.title,e.url,e.published_at,"
                         "e.outlet,e.link_ok FROM evidence e JOIN trades t ON t.news_id=e.news_id ORDER BY e.news_id"),
        "source_log": db.q("SELECT * FROM source_log ORDER BY id DESC LIMIT 60"),
        "costs": costs,
        "directives": db.q("SELECT d.id,d.at,d.changes,d.note,d.email_id,e.subject,e.from_addr FROM directives d "
                           "LEFT JOIN emails e ON e.message_id=d.email_id ORDER BY d.id"),
        "emails": db.q("SELECT message_id,direction,from_addr,subject,at,trusted,handled,folder FROM emails ORDER BY at DESC LIMIT 40"),
        "reports": db.q("SELECT day,sent_at,subject,quiet FROM reports ORDER BY day DESC"),
        "conditions": directives.effective_conditions(db),
        "liquidity_rule": config.liquidity_rule_text(),
        "excluded": db.q("SELECT symbol,title,url,score,exclusion,published_at FROM news "
                         "WHERE exclusion IS NOT NULL ORDER BY fetched_at DESC LIMIT 50"),
        "window": [config.WINDOW_START, config.WINDOW_END],
    }


def family(db):
    s = _stats(db)
    sh = config.FAMILY["share_pct"] / 100
    curve = [{"at": p["at"], "value": p["equity"] * sh} for p in _curve(db)]
    return {"family": config.FAMILY["name"], "share_pct": config.FAMILY["share_pct"],
            "start_value": 100000.0 * sh, "value": s["equity"] * sh, "cash": s["cash"] * sh,
            "gain": (s["equity"] - 100000.0) * sh, "return_pct": s["return_pct"], "curve": curve,
            "completed": s["completed"], "open": s["open"]}


def anand(db):
    s = _stats(db)
    return {"stats": s, "curve": _curve(db),
            "recent": db.q("SELECT symbol,pnl,pnl_pct,exit_reason,exit_filled_at FROM trades "
                           "WHERE status='completed' ORDER BY id DESC LIMIT 5")}


def build(db, now=None):
    """Everything the static dashboard needs, in one file. Public by design: no secrets, no email bodies."""
    from datetime import datetime, timezone
    return {"generated_at": (now or datetime.now(timezone.utc)).isoformat(),
            "demo": bool(db.kv_get("demo")),
            "karthik": karthik(db), "family": family(db), "anand": anand(db)}


def _dump(obj, dirpath, name):
    tmp = os.path.join(dirpath, name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=True, default=str)
    os.replace(tmp, os.path.join(dirpath, name))


def write(db, dirpath, now=None):
    """One public file per view, so a page only ever downloads its own view's data:
    state.json = Karthik (full), state.family.json = one family's share, state.anand.json = summary."""
    os.makedirs(dirpath, exist_ok=True)
    full = build(db, now)
    head = {"generated_at": full["generated_at"], "demo": full["demo"]}
    for view, name in (("karthik", "state.json"), ("family", "state.family.json"), ("anand", "state.anand.json")):
        _dump({**head, view: full[view]}, dirpath, name)
