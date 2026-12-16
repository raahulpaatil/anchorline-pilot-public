"""Alpaca paper broker client (stdlib only) and an in-memory fake for tests.

The paper-only guard runs in the constructor, so no code path can talk to a
non-paper trading endpoint.
"""
import datetime
import json
import urllib.error
import urllib.request
import uuid

from . import config


class BrokerError(RuntimeError):
    pass


class AlpacaPaper:
    def __init__(self, base_url=None, key_id=None, secret=None):
        self.base = config.assert_paper(base_url or config.broker_base_url())
        if key_id is None:
            key_id, secret = config.alpaca_keys()
        self._h = {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret,
                   "Content-Type": "application/json", "User-Agent": config.USER_AGENT}
        self.calls = 0

    def __repr__(self):  # never expose keys
        return f"AlpacaPaper({self.base})"

    def _req(self, method, url, body=None):
        self.calls += 1
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers=self._h)
        try:
            with urllib.request.urlopen(req, timeout=20, context=config.ssl_context()) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raise BrokerError(f"{method} {url.split('?')[0]} -> {e.code}: {e.read()[:200]!r}")
        except urllib.error.URLError as e:
            raise BrokerError(f"{method} {url.split('?')[0]} failed: {e.reason}")

    def account(self):
        a = self._req("GET", f"{self.base}/v2/account")
        cash = float(a["cash"])
        # Settled cash: the lower of the cash balance and the non-marginable buying power, so neither margin
        # (buying_power is 2x cash on a margin account) nor unsettled funds can ever be counted as spendable.
        nmbp = a.get("non_marginable_buying_power")
        settled = min(cash, float(nmbp)) if nmbp not in (None, "") else cash
        return {"equity": float(a["equity"]), "cash": cash, "settled_cash": settled,
                "buying_power": float(a.get("buying_power", 0)),     # reported for the audit trail, NEVER used to size
                "status": a.get("status"), "last_equity": float(a.get("last_equity", 0))}

    def positions(self):
        out = {}
        for p in self._req("GET", f"{self.base}/v2/positions"):
            out[p["symbol"]] = {"qty": float(p["qty"]), "avg_price": float(p["avg_entry_price"]),
                                "market_value": float(p["market_value"]),
                                "price": float(p["current_price"])}
        return out

    def asset(self, symbol):
        try:
            a = self._req("GET", f"{self.base}/v2/assets/{symbol}")
        except BrokerError:
            return None
        return {"tradable": bool(a.get("tradable")), "fractionable": bool(a.get("fractionable")),
                "status": a.get("status"), "exchange": a.get("exchange")}

    def last_price(self, symbol):
        d = self._req("GET", f"https://{config.DATA_HOST}/v2/stocks/{symbol}/trades/latest?feed=iex")
        return float(d["trade"]["p"])

    def liquidity(self, symbol):
        """20-day average daily dollar volume from daily bars. Consolidated feed first, IEX as a labelled fallback."""
        n = config.LIQUIDITY["lookback_days"]
        # Alpaca returns bars: null when no start is given, which would fail every name on the volume rule.
        start = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=45)).strftime("%Y-%m-%d")
        err = None
        for feed in ("sip", "iex"):
            try:
                d = self._req("GET", f"https://{config.DATA_HOST}/v2/stocks/{symbol}/bars?timeframe=1Day"
                                     f"&limit={n}&adjustment=raw&feed={feed}&sort=desc&start={start}")
            except BrokerError as e:
                err = f"{feed}: {e}"[:160]          # kept, so a data outage is not mistaken for a thin stock
                continue
            bars = d.get("bars") or []
            if len(bars) >= 5:
                adv = sum(b["v"] * b["c"] for b in bars) / len(bars)
                return {"avg_dollar_volume": adv, "days": len(bars), "feed": feed}
        return {"avg_dollar_volume": None, "days": 0, "feed": None, "error": err}

    def clock(self):
        c = self._req("GET", f"{self.base}/v2/clock")
        return {"is_open": c["is_open"], "next_open": c["next_open"], "next_close": c["next_close"]}

    def buy_notional(self, symbol, notional, client_order_id):
        o = self._req("POST", f"{self.base}/v2/orders", {
            "symbol": symbol, "notional": f"{notional:.2f}", "side": "buy", "type": "market",
            "time_in_force": "day", "client_order_id": client_order_id})
        return o["id"]

    def sell_qty(self, symbol, qty, client_order_id):
        o = self._req("POST", f"{self.base}/v2/orders", {
            "symbol": symbol, "qty": f"{qty:.9f}".rstrip("0").rstrip("."), "side": "sell",
            "type": "market", "time_in_force": "day", "client_order_id": client_order_id})
        return o["id"]

    def order(self, order_id):
        o = self._req("GET", f"{self.base}/v2/orders/{order_id}")
        return {"id": o["id"], "status": o["status"],
                "filled_qty": float(o.get("filled_qty") or 0),
                "filled_avg_price": float(o["filled_avg_price"]) if o.get("filled_avg_price") else None,
                "filled_at": o.get("filled_at"), "side": o.get("side")}

    def order_by_client(self, client_order_id):
        """The order we submitted under this client id, or None if the broker never saw it."""
        try:
            o = self._req("GET", f"{self.base}/v2/orders:by_client_order_id?client_order_id={client_order_id}")
        except BrokerError as e:
            if "-> 404" in str(e):
                return None
            raise
        return {"id": o["id"], "status": o["status"],
                "filled_qty": float(o.get("filled_qty") or 0),
                "filled_avg_price": float(o["filled_avg_price"]) if o.get("filled_avg_price") else None,
                "filled_at": o.get("filled_at"), "side": o.get("side")}

    def cancel_open_orders(self):
        self._req("DELETE", f"{self.base}/v2/orders")


class FakeBroker:
    """Deterministic in-memory broker for tests. Fills market orders at the set price."""

    def __init__(self, equity=100000.0, prices=None):
        self.cash = equity
        self.prices = dict(prices or {})
        self.pos = {}
        self.orders = {}
        self.calls = 0
        self.untradable = set()
        self.adv = {}             # symbol -> 20-day average dollar volume; default is liquid
        self.now_iso = "2026-12-16T14:40:00+00:00"
        self.fill_delay = False   # if True, orders stay 'new' until release()

    def _val(self):
        return sum(p["qty"] * self.prices[s] for s, p in self.pos.items())

    def account(self):
        v = self._val()
        # Like the real paper account: buying power is DOUBLE the cash (margin), which must never be used.
        return {"equity": self.cash + v, "cash": self.cash, "settled_cash": self.cash,
                "buying_power": self.cash * 2, "status": "ACTIVE", "last_equity": 100000.0}

    def positions(self):
        return {s: {"qty": p["qty"], "avg_price": p["avg"], "market_value": p["qty"] * self.prices[s],
                    "price": self.prices[s]} for s, p in self.pos.items() if p["qty"] > 1e-9}

    def asset(self, symbol):
        if symbol in self.untradable or symbol not in self.prices:
            return None
        return {"tradable": True, "fractionable": True, "status": "active", "exchange": "NASDAQ"}

    def last_price(self, symbol):
        return self.prices[symbol]

    def liquidity(self, symbol):
        return {"avg_dollar_volume": self.adv.get(symbol, 5e7), "days": 20, "feed": "sip"}

    def clock(self):
        return {"is_open": True, "next_open": "", "next_close": ""}

    def _new(self, symbol, side, qty, cid):
        oid = str(uuid.uuid4())
        self.orders[oid] = {"id": oid, "symbol": symbol, "side": side, "qty": qty, "cid": cid,
                            "status": "new", "filled_qty": 0.0, "filled_avg_price": None,
                            "filled_at": None}
        if not self.fill_delay:
            self._fill(oid)
        return oid

    allow_margin = False      # tests flip this to prove the engine never relies on the broker to stop a margin buy

    def _fill(self, oid):
        o = self.orders[oid]
        px = self.prices[o["symbol"]]
        if o["side"] == "buy":
            cost = o["qty"] * px
            limit = self.cash * 2 if self.allow_margin else self.cash       # the fake can be told to permit margin
            if cost > limit + 1e-6:
                o["status"] = "rejected"
                return
            self.cash -= cost
            p = self.pos.setdefault(o["symbol"], {"qty": 0.0, "avg": px})
            p["avg"] = (p["avg"] * p["qty"] + cost) / (p["qty"] + o["qty"])
            p["qty"] += o["qty"]
        else:
            p = self.pos.get(o["symbol"])
            if not p or p["qty"] + 1e-9 < o["qty"]:
                o["status"] = "rejected"
                return
            p["qty"] -= o["qty"]
            self.cash += o["qty"] * px
            if p["qty"] < 1e-9:
                del self.pos[o["symbol"]]
        o.update(status="filled", filled_qty=o["qty"], filled_avg_price=px, filled_at=self.now_iso)

    def release(self):
        for oid, o in self.orders.items():
            if o["status"] == "new":
                self._fill(oid)

    def buy_notional(self, symbol, notional, client_order_id):
        return self._new(symbol, "buy", notional / self.prices[symbol], client_order_id)

    def sell_qty(self, symbol, qty, client_order_id):
        return self._new(symbol, "sell", qty, client_order_id)

    def order(self, order_id):
        return dict(self.orders[order_id])

    def order_by_client(self, client_order_id):
        for o in self.orders.values():
            if o["cid"] == client_order_id:
                return dict(o)
        return None

    def cancel_open_orders(self):
        pass
