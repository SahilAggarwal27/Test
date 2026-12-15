"""Engine: login state, scheduling, entries, SL management, exits, risk guard."""
import datetime as dt
import logging
import threading
import time
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from kiteconnect import KiteConnect

from . import strategies as strat_mod
from .broker import FINAL, KiteBroker, PaperBroker, rtick
from .settings import IST, env, hm, now, today

log = logging.getLogger("engine")

INDICES = {
    "NIFTY": {"spot": "NSE:NIFTY 50", "opt_exchange": "NFO", "name": "NIFTY"},
    "SENSEX": {"spot": "BSE:SENSEX", "opt_exchange": "BFO", "name": "SENSEX"},
}
VIX = "NSE:INDIA VIX"


class Ctx:
    """What a strategy can see."""

    def __init__(self, eng):
        self.e = eng
        self.today = today()

    def meta(self, idx):
        return INDICES[idx]

    def options(self, idx):
        return self.e.options(idx)

    def nearest_expiry(self, idx):
        exps = sorted({o["expiry"] for o in self.e.options(idx) if o["expiry"] >= self.today})
        return exps[0] if exps else dt.date.max

    def spot(self, idx):
        k = INDICES[idx]["spot"]
        return self.e.broker.ltp([k])[k]

    def vix(self):
        try:
            return self.e.broker.ltp([VIX])[VIX]
        except Exception:
            return None

    def has_open(self, strategy, idx, side):
        return bool(self.e.db.q(
            "SELECT 1 FROM positions WHERE strategy=? AND idx=? AND side=? AND status IN ('OPEN','EXITING','PENDING')",
            (strategy, idx, side)))

    def window_hl(self, token, start, end):
        d = self.today
        frm = dt.datetime.combine(d, hm(start))
        to = dt.datetime.combine(d, hm(end))
        candles = self.e.broker.historical(token, frm, to, "minute")
        # candles starting in [start, end) -> window ends exactly at `end`
        c = [x for x in candles if hm(start) <= x["date"].astimezone(IST).time().replace(tzinfo=None) < hm(end)]
        if not c:
            return None, None
        return min(x["low"] for x in c), max(x["high"] for x in c)

    def log(self, msg):
        self.e.event("INFO", msg)


class Engine:
    def __init__(self, cfg, db, alerts):
        self.cfg, self.db, self.alerts = cfg, db, alerts
        self.x = cfg["execution"]
        self.lock = threading.RLock()
        self.broker = None
        self.strategies = strat_mod.build(cfg["strategies"])
        self._opt_cache = {}
        self._open_since = {}
        self._tok = None
        self.sched = BackgroundScheduler(timezone=IST)
        for s in cfg["strategies"]:
            if self.db.get(f"enabled:{s['name']}") is None:
                self.db.set(f"enabled:{s['name']}", int(bool(s.get("enabled"))))

    # ---------- helpers ----------
    def event(self, level, msg, alert=False):
        log.info("%s %s", level, msg)
        self.db.log(level, msg)
        if alert:
            self.alerts.send(msg)

    def buf(self, p):
        return max(self.x["min_buffer_pts"], p * self.x["buffer_pct"] / 100)

    def is_holiday(self):
        d = today()
        return d.weekday() >= 5 or str(d) in [str(h) for h in self.cfg.get("holidays", [])]

    def halted(self):
        return self.db.get("halted_on") == str(today())

    def enabled(self, name):
        return self.db.get(f"enabled:{name}") == "1"

    def options(self, idx):
        key = (idx, today())
        if key not in self._opt_cache:
            m = INDICES[idx]
            seg = f"{m['opt_exchange']}-OPT"
            self._opt_cache = {k: v for k, v in self._opt_cache.items() if k[1] == today()}
            self._opt_cache[key] = [o for o in self.broker.instruments(m["opt_exchange"])
                                    if o["name"] == m["name"] and o["segment"] == seg]
        return self._opt_cache[key]

    # ---------- login ----------
    def kite_login_url(self):
        return KiteConnect(api_key=env("KITE_API_KEY")).login_url()

    def complete_login(self, request_token):
        if self.cfg.get("token_file"):
            raise RuntimeError("login is done by the data collector (token_file set) - not logging in here")
        k = KiteConnect(api_key=env("KITE_API_KEY"))
        sess = k.generate_session(request_token, api_secret=env("KITE_API_SECRET"))
        self.db.set("access_token", sess["access_token"])
        self.db.set("token_date", str(today()))
        self.connect()
        self.event("INFO", f"Logged in to Kite ({sess.get('user_id')}). Mode: {self.cfg['mode'].upper()}", alert=True)

    def _use_token(self, tok):
        kb = KiteBroker(env("KITE_API_KEY"), tok)
        kb.profile()
        self.broker = kb if self.cfg["mode"] == "live" else PaperBroker(kb, self.db)
        self._tok = tok

    def connect(self):
        tf = self.cfg.get("token_file")
        if tf:  # shared login: reuse the data collector's daily token, never create our own session
            try:
                f = Path(tf)
                if dt.datetime.fromtimestamp(f.stat().st_mtime, IST).date() != today():
                    raise ValueError("not refreshed today")
                tok = f.read_text().strip()
            except Exception:
                self.broker, self._tok = None, None
                return False
            if tok == self._tok:
                return self.broker is not None  # same token as last check: no new Kite call
            try:
                self._use_token(tok)
                self.db.set("token_date", str(today()))
                self.event("INFO", f"Using data collector's Kite login. Mode: {self.cfg['mode'].upper()}", alert=True)
                return True
            except Exception as e:
                self.broker, self._tok = None, tok  # remember bad token so we don't retry/spam until it changes
                self.event("ERROR", f"Collector token rejected by Kite: {e}", alert=True)
                return False
        tok = self.db.get("access_token")
        if not tok or self.db.get("token_date") != str(today()):
            self.broker = None
            return False
        try:
            self._use_token(tok)
            return True
        except Exception as e:
            self.broker = None
            self.event("ERROR", f"Kite session invalid: {e}")
            return False

    def ready(self):
        if self.cfg.get("token_file"):
            return self.connect()
        if self.broker and self.db.get("token_date") == str(today()):
            return True
        return self.connect()

    def login_reminder(self):
        if self.is_holiday() or self.ready():
            return
        if self.cfg.get("token_file"):
            self.alerts.send("Trader: data collector's Kite login not found for today - auto-trading paused until it is.")
        else:
            self.alerts.send(f"Kite login needed for auto-trading today. Tap: {self.cfg['public_url']}/login")

    # ---------- entries ----------
    def run_entry(self, strategy):
        with self.lock:
            if self.is_holiday() or not self.enabled(strategy.name):
                return
            if self.halted():
                self.event("WARN", f"{strategy.name}: halted today, entry skipped")
                return
            if not self.ready():
                self.event("ERROR", f"{strategy.name}: NOT LOGGED IN - entry skipped", alert=True)
                return
            try:
                q = self.broker.quote([INDICES["NIFTY"]["spot"]])[INDICES["NIFTY"]["spot"]]
                ts = q.get("timestamp")
                if ts and ts.date() != today():
                    self.event("INFO", "Market closed today, entry skipped")
                    return
            except Exception:
                pass
            try:
                specs = strategy.entries(Ctx(self))
            except Exception as e:
                self.event("ERROR", f"{strategy.name}: entry calc failed: {e}", alert=True)
                return
            for s in specs:
                try:
                    self.place_entry(s)
                except Exception as e:
                    self.event("ERROR", f"{s.strategy} {s.symbol}: entry order failed: {e}", alert=True)

    def place_entry(self, s):
        lots = int(next(c for c in self.cfg["strategies"] if c["name"] == s.strategy).get("lots", 1))
        if lots > self.cfg["risk"]["max_lots_per_order"]:
            raise ValueError(f"{lots} lots exceeds max_lots_per_order")
        key = f"{s.exchange}:{s.symbol}"
        ltp = self.broker.ltp([key])[key]
        if ltp > s.entry_trigger + 0.05:
            oid = self.broker.place(s.exchange, s.symbol, "SELL", s.qty, "SL",
                                    price=rtick(s.entry_trigger - self.buf(s.entry_trigger)),
                                    trigger=rtick(s.entry_trigger), product=self.x["product"], tag=s.strategy[:20])
            how = f"SL-SELL armed @ {s.entry_trigger}"
        else:  # already below the low -> sell now
            oid = self.broker.place(s.exchange, s.symbol, "SELL", s.qty, "LIMIT",
                                    price=rtick(ltp - self.buf(ltp)), product=self.x["product"], tag=s.strategy[:20])
            how = f"already below low, SELL now (ltp {ltp})"
        self.db.x(
            "INSERT INTO positions(strategy,idx,side,exchange,symbol,token,expiry,qty,entry_trigger,sl_trigger,status,"
            "entry_order_id,opened_on,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (s.strategy, s.idx, s.side, s.exchange, s.symbol, s.token, s.expiry, s.qty, s.entry_trigger,
             s.sl_trigger, "PENDING", oid, str(today()), now().isoformat()))
        self.event("INFO", f"{s.strategy} {s.symbol} x{s.qty}: {how}, SL {s.sl_trigger}", alert=True)

    # ---------- order management ----------
    def place_sl(self, p):
        key = f"{p['exchange']}:{p['symbol']}"
        ltp = self.broker.ltp([key])[key]
        if ltp >= p["sl_trigger"] - 0.05:
            self.exit_now(p, f"SL {p['sl_trigger']} already breached (ltp {ltp})")
            return
        oid = self.broker.place(p["exchange"], p["symbol"], "BUY", p["qty"], "SL",
                                price=rtick(p["sl_trigger"] + self.buf(p["sl_trigger"])),
                                trigger=rtick(p["sl_trigger"]), product=self.x["product"], tag=p["strategy"][:20])
        self.db.update_pos(p["id"], sl_order_id=oid, sl_placed_on=str(today()))

    def exit_now(self, p, reason):
        o = self.broker.orders()
        if p.get("sl_order_id") and o.get(p["sl_order_id"], {}).get("status") not in FINAL | {None}:
            try:
                self.broker.cancel(p["sl_order_id"])
            except Exception as e:
                self.event("WARN", f"cancel SL {p['sl_order_id']} failed: {e}")
        key = f"{p['exchange']}:{p['symbol']}"
        ltp = self.broker.ltp([key])[key]
        oid = self.broker.place(p["exchange"], p["symbol"], "BUY", p["qty"], "LIMIT",
                                price=rtick(ltp + self.buf(ltp)), product=self.x["product"], tag=p["strategy"][:20])
        self.db.update_pos(p["id"], status="EXITING", exit_order_id=oid, exit_reason=reason)
        self.event("INFO", f"{p['strategy']} {p['symbol']}: exiting - {reason}")

    def close(self, p, price, reason=None):
        pnl = (p["entry_price"] - price) * p["qty"]
        self.db.update_pos(p["id"], status="CLOSED", exit_price=price, closed_on=str(today()),
                           exit_reason=reason or p.get("exit_reason"))
        self.event("INFO", f"CLOSED {p['strategy']} {p['symbol']} sold {p['entry_price']} -> bought {price} | "
                           f"{reason or p.get('exit_reason')} | P&L ₹{pnl:,.0f}", alert=True)

    def chase(self, oid, side, key):
        t = self._open_since.setdefault(oid, time.time())
        if time.time() - t < self.x["chase_seconds"]:
            return
        ltp = self.broker.ltp([key])[key]
        b = 2 * self.buf(ltp)
        price = rtick(ltp + b if side == "BUY" else ltp - b)
        try:
            self.broker.modify(oid, order_type="LIMIT", price=price)
            self.event("INFO", f"re-priced {side} {key} to {price}")
        except Exception as e:
            self.event("WARN", f"modify {oid} failed: {e}")
        self._open_since[oid] = time.time()

    def monitor(self):
        n = now()
        if self.is_holiday() or not (dt.time(9, 15, 20) <= n.time() <= dt.time(15, 30)):
            return
        with self.lock:
            if not self.ready():
                return
            try:
                if self.broker.paper:
                    self.broker.simulate()
                orders = self.broker.orders()
                for p in self.db.positions(["PENDING", "OPEN", "EXITING"]):
                    self._sync(p, orders)
                self.risk_check()
            except Exception as e:
                self.event("ERROR", f"monitor: {e}")

    def _sync(self, p, orders):
        key = f"{p['exchange']}:{p['symbol']}"
        if p["status"] == "PENDING":
            if p["opened_on"] != str(today()):
                self.db.update_pos(p["id"], status="CANCELLED", exit_reason="entry expired")
                return
            o = orders.get(p["entry_order_id"])
            if not o:
                return
            st = o["status"]
            if st == "COMPLETE":
                self.db.update_pos(p["id"], status="OPEN", entry_price=o["average_price"])
                p = self.db.q("SELECT * FROM positions WHERE id=?", (p["id"],))[0]
                self.event("INFO", f"FILLED SELL {p['symbol']} x{p['qty']} @ {p['entry_price']} | SL {p['sl_trigger']}",
                           alert=True)
                self.place_sl(p)
            elif st in ("CANCELLED", "REJECTED"):
                self.db.update_pos(p["id"], status="CANCELLED", exit_reason=f"entry {st}: {o.get('status_message')}")
                if st == "REJECTED":
                    self.event("ERROR", f"ENTRY REJECTED {p['symbol']}: {o.get('status_message')}", alert=True)
            elif st == "OPEN":
                self.chase(p["entry_order_id"], "SELL", key)
        elif p["status"] == "OPEN":
            if p["sl_placed_on"] != str(today()):
                self.place_sl(p)  # day orders expire; re-arm SL every morning for carried positions
                return
            o = orders.get(p["sl_order_id"])
            if not o:
                return
            st = o["status"]
            if st == "COMPLETE":
                self.close(p, o["average_price"], "SL hit")
            elif st in ("CANCELLED", "REJECTED"):
                self.event("ERROR", f"SL order {st} for {p['symbol']}: {o.get('status_message')} - exiting", alert=True)
                self.exit_now(p, f"SL order {st}")
            elif st == "OPEN":
                self.chase(p["sl_order_id"], "BUY", key)
        elif p["status"] == "EXITING":
            o = orders.get(p["exit_order_id"])
            if not o:
                return
            st = o["status"]
            if st == "COMPLETE":
                self.close(p, o["average_price"])
            elif st in ("CANCELLED", "REJECTED"):
                self.event("ERROR", f"exit order {st} for {p['symbol']}: {o.get('status_message')} - retrying", alert=True)
                self.exit_now(p, p.get("exit_reason") or "retry")
            elif st == "OPEN":
                self.chase(p["exit_order_id"], "BUY", key)

    def day_pnl(self):
        realised = sum((r["entry_price"] - r["exit_price"]) * r["qty"] for r in
                       self.db.q("SELECT * FROM positions WHERE status='CLOSED' AND closed_on=?", (str(today()),)))
        open_ = self.db.positions(["OPEN", "EXITING"])
        unreal = 0.0
        if open_:
            ltps = self.broker.ltp([f"{p['exchange']}:{p['symbol']}" for p in open_])
            for p in open_:
                l = ltps.get(f"{p['exchange']}:{p['symbol']}")
                if l is not None and p["entry_price"] is not None:
                    unreal += (p["entry_price"] - l) * p["qty"]
        return realised, unreal

    def risk_check(self):
        if self.halted():
            return
        r, u = self.day_pnl()
        if r + u <= -abs(self.cfg["risk"]["max_loss_rupees"]):
            self.halt(f"MAX LOSS hit (₹{r + u:,.0f}) - squaring off everything, trading halted today")

    def halt(self, reason):
        with self.lock:
            self.db.set("halted_on", str(today()))
            self.event("ERROR", reason, alert=True)
            if self.ready():
                self.square_off(lambda p: True, "kill switch")

    def resume(self):
        self.db.set("halted_on", None)
        self.event("INFO", "Trading resumed", alert=True)

    def square_off(self, pred, reason):
        orders = self.broker.orders()
        for p in self.db.positions(["PENDING", "OPEN"]):
            if not pred(p):
                continue
            if p["status"] == "PENDING":
                o = orders.get(p["entry_order_id"], {})
                if o.get("status") not in FINAL:
                    try:
                        self.broker.cancel(p["entry_order_id"])
                    except Exception as e:
                        self.event("WARN", f"cancel entry failed: {e}")
                self.db.update_pos(p["id"], status="CANCELLED", exit_reason=reason)
            else:
                self.exit_now(p, reason)

    def expiry_squareoff(self):
        with self.lock:
            if self.is_holiday() or not self.ready():
                return
            self.square_off(lambda p: p["expiry"] == str(today()), "expiry square-off")

    def cancel_pending(self):
        with self.lock:
            if self.is_holiday() or not self.ready():
                return
            self.square_off(lambda p: p["status"] == "PENDING", "entry not triggered")

    def eod_summary(self):
        if self.is_holiday():
            return
        closed = self.db.q("SELECT * FROM positions WHERE status='CLOSED' AND closed_on=?", (str(today()),))
        pnl = sum((r["entry_price"] - r["exit_price"]) * r["qty"] for r in closed)
        open_ = self.db.positions(["OPEN"])
        lines = [f"EOD {today()} | Realised ₹{pnl:,.0f} | Closed {len(closed)} | Carrying {len(open_)}"]
        lines += [f"• {p['symbol']} x{p['qty']} sold {p['entry_price']} SL {p['sl_trigger']}" for p in open_]
        self.alerts.send("\n".join(lines))

    # ---------- scheduler ----------
    def start(self):
        s, sc = self.sched, self.cfg["schedule"]
        cron = dict(day_of_week="mon-fri")
        for t in sc["login_reminders"]:
            s.add_job(self.login_reminder, "cron", hour=hm(t).hour, minute=hm(t).minute, **cron)
        for st in self.strategies:
            t = hm(st.entry_time)
            s.add_job(self.run_entry, "cron", args=[st], hour=t.hour, minute=t.minute,
                      second=self.x["entry_delay_sec"], misfire_grace_time=60, **cron)
        for fn, key in [(self.expiry_squareoff, "expiry_squareoff"), (self.cancel_pending, "cancel_pending"),
                        (self.eod_summary, "eod_summary")]:
            t = hm(sc[key])
            s.add_job(fn, "cron", hour=t.hour, minute=t.minute, misfire_grace_time=120, **cron)
        s.add_job(self.monitor, "interval", seconds=self.x["monitor_interval_sec"], max_instances=1, coalesce=True)
        s.start()
        self.connect()
        self.event("INFO", f"Engine started ({self.cfg['mode'].upper()}), strategies: "
                           + ", ".join(f"{x.name}{'' if self.enabled(x.name) else '(off)'}" for x in self.strategies))
