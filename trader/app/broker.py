"""Broker layer: KiteBroker (live) and PaperBroker (same interface, simulated fills on live LTP)."""
from kiteconnect import KiteConnect

from .settings import today

TICK = 0.05
FINAL = {"COMPLETE", "CANCELLED", "REJECTED"}


def rtick(p):
    return max(TICK, round(round(p / TICK) * TICK, 2))


class KiteBroker:
    paper = False

    def __init__(self, api_key, access_token):
        self.kite = KiteConnect(api_key=api_key)
        self.kite.set_access_token(access_token)

    def profile(self):
        return self.kite.profile()

    def ltp(self, keys):
        keys = list(dict.fromkeys(keys))
        if not keys:
            return {}
        return {k: v["last_price"] for k, v in self.kite.ltp(keys).items()}

    def quote(self, keys):
        return self.kite.quote(list(keys))

    def instruments(self, exchange):
        return self.kite.instruments(exchange)

    def historical(self, token, frm, to, interval="minute"):
        return self.kite.historical_data(token, frm, to, interval)

    def place(self, exchange, symbol, side, qty, order_type, price=None, trigger=None, product="NRML", tag=None):
        return str(self.kite.place_order(
            variety="regular", exchange=exchange, tradingsymbol=symbol, transaction_type=side,
            quantity=qty, product=product, order_type=order_type, price=price,
            trigger_price=trigger, validity="DAY", tag=tag))

    def modify(self, oid, order_type=None, price=None, trigger=None):
        self.kite.modify_order(variety="regular", order_id=oid, order_type=order_type,
                               price=price, trigger_price=trigger)

    def cancel(self, oid):
        self.kite.cancel_order(variety="regular", order_id=oid)

    def orders(self):
        return {str(o["order_id"]): o for o in self.kite.orders()}


class PaperBroker:
    """Uses live Kite market data, simulates order fills locally (persisted in sqlite)."""
    paper = True

    def __init__(self, data, db):
        self.data = data
        self.db = db

    def profile(self):
        return self.data.profile()

    def ltp(self, keys):
        return self.data.ltp(keys)

    def quote(self, keys):
        return self.data.quote(keys)

    def instruments(self, exchange):
        return self.data.instruments(exchange)

    def historical(self, *a, **k):
        return self.data.historical(*a, **k)

    def place(self, exchange, symbol, side, qty, order_type, price=None, trigger=None, product="NRML", tag=None):
        status = "TRIGGER PENDING" if order_type == "SL" else "OPEN"
        oid = self.db.x(
            "INSERT INTO paper_orders(exchange,symbol,side,qty,order_type,price,trigger,status,created_on) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (exchange, symbol, side, qty, order_type, price, trigger, status, str(today())))
        return f"P{oid}"

    def modify(self, oid, order_type=None, price=None, trigger=None):
        r = self.db.q("SELECT * FROM paper_orders WHERE id=?", (int(oid[1:]),))[0]
        status = r["status"]
        if order_type == "LIMIT" and status == "TRIGGER PENDING":
            status = "OPEN"
        self.db.x("UPDATE paper_orders SET order_type=?,price=?,trigger=?,status=? WHERE id=?",
                  (order_type or r["order_type"], price if price is not None else r["price"],
                   trigger if trigger is not None else r["trigger"], status, r["id"]))

    def cancel(self, oid):
        self.db.x("UPDATE paper_orders SET status='CANCELLED' WHERE id=? AND status IN ('OPEN','TRIGGER PENDING')",
                  (int(oid[1:]),))

    def _expire_old(self):
        self.db.x("UPDATE paper_orders SET status='CANCELLED',msg='expired' "
                  "WHERE created_on<? AND status IN ('OPEN','TRIGGER PENDING')", (str(today()),))

    def orders(self):
        self._expire_old()
        rows = self.db.q("SELECT * FROM paper_orders WHERE created_on=?", (str(today()),))
        return {f"P{r['id']}": {"order_id": f"P{r['id']}", "status": r["status"], "average_price": r["avg"] or 0,
                                "status_message": r["msg"], "tradingsymbol": r["symbol"]} for r in rows}

    def simulate(self):
        self._expire_old()
        rows = self.db.q("SELECT * FROM paper_orders WHERE status IN ('OPEN','TRIGGER PENDING')")
        if not rows:
            return
        ltps = self.ltp([f"{r['exchange']}:{r['symbol']}" for r in rows])
        for r in rows:
            l = ltps.get(f"{r['exchange']}:{r['symbol']}")
            if l is None:
                continue
            sell = r["side"] == "SELL"
            status = r["status"]
            if status == "TRIGGER PENDING":
                if (sell and l <= r["trigger"]) or (not sell and l >= r["trigger"]):
                    status = "OPEN"
            if status == "OPEN":
                if (sell and l >= r["price"]) or (not sell and l <= r["price"]):
                    self.db.x("UPDATE paper_orders SET status='COMPLETE',avg=? WHERE id=?", (l, r["id"]))
                    continue
            if status != r["status"]:
                self.db.x("UPDATE paper_orders SET status=? WHERE id=?", (status, r["id"]))
