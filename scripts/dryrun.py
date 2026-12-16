"""Read-only measurement: REAL public news feeds, FAKE broker and mailbox, in-memory DB.
Nothing is traded, nothing is sent, no credentials are used. Reports how many candidates clear each bar.
The liquidity filter needs Alpaca market data (keys), so it is NOT applied here; counts are an upper bound."""
import os
import sys
from collections import Counter
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anchorline import config, net
from anchorline.broker import FakeBroker
from anchorline.db import DB
from anchorline.engine import Pilot
from anchorline.mailer import FakeMailbox
from anchorline.net import Http

db = DB(":memory:")
http = Http()
p = Pilot(db, FakeBroker(), http, FakeMailbox())
now = datetime.now(timezone.utc)
print("now (UTC):", now.isoformat(timespec="minutes"))
for i in range(4):
    print(f"scan {i+1}:", p.scan(now), flush=True)   # each scan opens up to 40 articles; repeat to drain the backlog
for s in db.q("SELECT id,status,status_reason FROM sources"):
    print(f"  {s['id']:13} {s['status']:9} {s['status_reason']}")

rows = db.q("SELECT * FROM news WHERE direction='long' ORDER BY score DESC")
print(f"\nlong signals in the last 24h of followed feeds: {len(rows)}")
bar = config.DEFAULT_CONDITIONS["min_signal_score"]
for th in (0.40, bar, 0.25, 0.20):
    sel = [r for r in rows if r["score"] >= th]
    print(f"  score >= {th:.2f}: {len(sel):3d} signals, {len({r['symbol'] for r in sel}):3d} distinct stocks"
          f"   by source {dict(Counter(r['source_id'] for r in sel))}")

cands = [r for r in rows if r["score"] >= bar]
ok_links, seen = 0, set()
for r in cands:
    if r["symbol"] in seen:
        continue
    seen.add(r["symbol"])
    good, note = net.verify_link(http, r["url"])
    ok_links += good
print(f"\nat the {bar:.2f} bar: {len(seen)} distinct stocks; {ok_links} of them have an article link that opens logged out")
print("top 10:")
for r in cands[:10]:
    print(f"  {r['symbol']:6} {r['score']:+.2f} [{r['source_id']}] {r['title'][:80]}")
print(f"\nHTTP calls: {http.calls}. Liquidity filter not applied (needs Alpaca data).")
