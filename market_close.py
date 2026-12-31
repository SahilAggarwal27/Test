#!/usr/bin/env python3
# Daily market-close WhatsApp (via Maytapi): NIFTY + SENSEX + BANK NIFTY close with up/down, top 4 and bottom 4 sector indices.
#   python3 market_close.py --setup     one-time: asks for Maytapi product id, phone id, API token (hidden) and numbers
#   python3 market_close.py --dry-run   print today's message, send nothing
#   python3 market_close.py             build, CHECK and send the close message (cron 15:36 IST, Mon-Fri; skips market holidays)
#                                       checks: every Kite number matches NSE (0.05%) / Moneycontrol or Yahoo for SENSEX (0.15%), today's data,
#                                       no 0.00 change, sane moves; retries ~12 min. After that a faulty SECOND source does not block:
#                                       SENSEX may be confirmed by Kite NIFTY's move, NSE site down -> Yahoo NIFTY + BANK NIFTY, tiny gaps ->
#                                       sent with Kite's numbers + a note to cfg "admin". Really wrong data -> NOT sent, warning to "admin"
#   python3 market_close.py --open      same message titled "Market Open" (cron 09:16 IST)
#                                       open checks are looser (feeds are seconds apart in the first minutes; Yahoo's BSE
#                                       feed lags at the open, so SENSEX is checked against Kite NIFTY's move instead).
#                                       Open: if only small cross-check gaps remain after retries, Kite's numbers are sent
#                                       and admin gets a note; gross errors (missing/zero/stale/huge moves) still block.
#   python3 market_close.py --groups D R    list your WhatsApp groups whose name contains "D R" (ids to add)
#   python3 market_close.py --add-to ID     add a number / group id to the recipients
# Data: Zerodha Kite quotes (all 16 indices). Every number is cross-checked: NSE allIndices (NIFTY, BANK NIFTY, sectors), Moneycontrol + Yahoo (SENSEX).
# Settings live only on the server in /root/kite/.maytapi.json (chmod 600) - never in GitHub.
import json, os, sys, time, getpass, datetime, urllib.request, urllib.error, http.cookiejar
CFG = "/root/kite/.maytapi.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

def setup():
    c = {}
    if os.path.exists(CFG): c = json.load(open(CFG))
    def ask(k, label, secret=False):
        cur = c.get(k, "")
        v = (getpass.getpass if secret else input)(f"{label}{' [keep current]' if cur else ''}: ").strip()
        if v: c[k] = v
    ask("product_id", "Maytapi Product ID")
    ask("phone_id", "Maytapi Phone ID")
    ask("token", "Maytapi API token (hidden while typing)", secret=True)
    ask("to", "Send to (comma separated: 91XXXXXXXXXX numbers and/or group ids like 1203...@g.us)")
    json.dump(c, open(CFG, "w")); os.chmod(CFG, 0o600)
    print("saved ->", CFG)

def get(url, headers=None, opener=None, timeout=25):
    rq = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,text/html,*/*", "Accept-Language": "en-US,en;q=0.9", **(headers or {})})
    with (opener.open if opener else urllib.request.urlopen)(rq, timeout=timeout) as r: return r.read().decode("utf-8", "ignore")

def nse_all():
    cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    get("https://www.nseindia.com/market-data/live-market-indices", opener=op)          # sets cookies
    d = json.loads(get("https://www.nseindia.com/api/allIndices", {"Referer": "https://www.nseindia.com/market-data/live-market-indices"}, op))
    ts = d.get("timestamp", "")                                                           # e.g. 15-Dec-2026 15:30
    day = datetime.datetime.strptime(ts.split(" ")[0], "%d-%b-%Y").date() if ts else None
    rows = d.get("data", [])
    nifty = next((r for r in rows if r.get("index") == "NIFTY 50"), None)
    MAIN = {"NIFTY BANK", "NIFTY IT", "NIFTY AUTO", "NIFTY PHARMA", "NIFTY FMCG", "NIFTY METAL", "NIFTY REALTY", "NIFTY ENERGY", "NIFTY MEDIA",
            "NIFTY PSU BANK", "NIFTY PRIVATE BANK", "NIFTY FINANCIAL SERVICES", "NIFTY OIL & GAS", "NIFTY CONSUMER DURABLES"}   # main sectors only
    sect = [r for r in rows if (r.get("index") or "").upper() in MAIN]
    q = lambda r: {"name": r["index"].title().replace(" It", " IT").replace("Fmcg", "FMCG").replace("Psu", "PSU"),
                   "last": float(r["last"]), "chg": float(r.get("variation") or 0), "pct": float(r.get("percentChange") or 0)}
    return day, (q(nifty) if nifty else None), [q(r) for r in sect]

def yahoo(sym):
    # live price from the chart meta; previous close = last daily bar BEFORE the quote's day
    # (meta chartPreviousClose/previousClose can be a day old, which made the % change wrong on 31-Dec-2026)
    base = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}"
    m = json.loads(get(base + "?range=1d&interval=1m"))["chart"]["result"][0]["meta"]
    last = float(m["regularMarketPrice"]); at = datetime.datetime.fromtimestamp(int(m["regularMarketTime"]), IST)
    d = json.loads(get(base + "?range=1mo&interval=1d"))["chart"]["result"][0]
    prev = [float(c) for t, c in zip(d["timestamp"], d["indicators"]["quote"][0]["close"])
            if c and datetime.datetime.fromtimestamp(int(t), IST).date() < at.date()][-1]
    return {"src": "Yahoo", "last": last, "chg": last - prev, "pct": (last - prev) / prev * 100, "at": at}

def moneycontrol_sensex():
    d = json.loads(get("https://priceapi.moneycontrol.com/pricefeed/notapplicable/inidicesindia/in%3BSEN"))["data"]
    last, prev = float(d["pricecurrent"]), float(d["priceprevclose"])
    return {"src": "Moneycontrol", "last": last, "chg": last - prev, "pct": (last - prev) / prev * 100,
            "at": datetime.datetime.fromtimestamp(int(d["lastupd_epoch"]), IST)}

KITE = {"NIFTY 50": "NSE:NIFTY 50", "SENSEX": "BSE:SENSEX", "Nifty Bank": "NSE:NIFTY BANK", "Nifty IT": "NSE:NIFTY IT",
        "Nifty Auto": "NSE:NIFTY AUTO", "Nifty Pharma": "NSE:NIFTY PHARMA", "Nifty FMCG": "NSE:NIFTY FMCG", "Nifty Metal": "NSE:NIFTY METAL",
        "Nifty Realty": "NSE:NIFTY REALTY", "Nifty Energy": "NSE:NIFTY ENERGY", "Nifty Media": "NSE:NIFTY MEDIA", "Nifty PSU Bank": "NSE:NIFTY PSU BANK",
        "Nifty Private Bank": "NSE:NIFTY PVT BANK", "Nifty Financial Services": "NSE:NIFTY FIN SERVICE", "Nifty Oil & Gas": "NSE:NIFTY OIL AND GAS",
        "Nifty Consumer Durables": "NSE:NIFTY CONSR DURBL"}

def kite_all():
    """Primary source: Zerodha Kite quotes (same login/token as kite_eod_collect.py)."""
    sys.path.insert(0, "/root/kite")
    from pathlib import Path
    from kite_http_auto import load_credentials, http_login, API_KEY, TOKEN_FILE
    from kiteconnect import KiteConnect
    tf = Path(TOKEN_FILE)
    tok = tf.read_text().strip() if tf.exists() and (time.time() - tf.stat().st_mtime) / 3600 < 6 else None
    k = KiteConnect(api_key=API_KEY)
    for attempt in (0, 1):
        if not tok: tok = http_login(load_credentials())
        k.set_access_token(tok)
        try: q = k.quote(list(KITE.values())); break
        except Exception:
            if attempt: raise
            tok = None                                       # stale token -> log in again once
    out = {}
    for nm, sym in KITE.items():
        r = q.get(sym)
        if not r: continue
        last, prev = float(r["last_price"]), float(r["ohlc"]["close"])
        out[nm] = {"name": nm, "last": last, "chg": last - prev, "pct": (last - prev) / prev * 100 if prev else 0}
    return out

def collect():
    """Returns today, kite quotes {name: q}, NSE quotes {name: q} (cross-check), NSE data day, SENSEX second sources [q] (cross-check)."""
    today = datetime.datetime.now(IST).date()
    kq, nq, nday, sx = {}, {}, None, []
    try: kq = kite_all()
    except Exception as e: print("Kite failed:", e)
    try:
        nday, nifty, sect = nse_all()
        for r in ([nifty] if nifty else []) + sect: nq[r["name"]] = r
    except Exception as e: print("NSE failed:", e)
    for nm, fn in (("Moneycontrol", moneycontrol_sensex), ("Yahoo", lambda: yahoo("^BSESN"))):
        try: sx.append(fn())
        except Exception as e: print(nm, "failed:", e)
    yn = {}
    if nday is None:                                         # NSE site down/blocked -> Yahoo for the two main NSE indices
        for n, sym in (("NIFTY 50", "^NSEI"), ("Nifty Bank", "^NSEBANK")):
            try: yn[n] = yahoo(sym)
            except Exception as e: print("Yahoo", n, "failed:", e)
    return today, kq, nq, nday, sx, yn

def verify(today, kq, nq, nday, sx, yn=None, closing=True):
    """Every number in the message comes from Kite and must match a second source.
    Returns (hard, soft): hard = never send; soft = second-source trouble (sent with a note once retries are over)."""
    hard, soft = [], []
    need = list(KITE)
    miss = [n for n in need if n not in kq]
    if miss: hard.append("Kite missing: " + ", ".join(miss))
    nse_down = nday is None
    if nse_down:                                             # Yahoo must show TODAY's data (so holidays never send) and match Kite
        yn = yn or {}
        ok = [n for n in ("NIFTY 50", "Nifty Bank") if n in kq and n in yn and yn[n]["at"].date() == today
              and abs(yn[n]["last"] - kq[n]["last"]) / kq[n]["last"] <= 0.004 and abs(yn[n]["pct"] - kq[n]["pct"]) <= 0.35]
        if len(ok) == 2: soft.append("NSE site not reachable - NIFTY and BANK NIFTY matched Yahoo, sectors are Kite only")
        else: hard.append("NSE site not reachable and Yahoo does not confirm NIFTY / BANK NIFTY")
    elif nday != today: hard.append("NSE cross-check data is not from today (%s)" % nday)
    now = datetime.datetime.now(IST)
    for n in need:
        if n not in kq: continue
        q = kq[n]
        if abs(q["pct"]) > 8: hard.append("%s move %.2f%% looks wrong" % (n, q["pct"]))
        if abs(q["chg"]) < 0.005: hard.append("%s change is 0.00 - not updated" % n)
        if n == "SENSEX":
            ny = kq.get("NIFTY 50")
            refs = [o for o in sx if o["at"].date() == today and (closing or (now - o["at"]).total_seconds() < 180)]
            if refs:
                tol, ptol = (0.0015, 0.15) if closing else (0.004, 0.35)
                if any(abs(o["last"] - q["last"]) / q["last"] <= tol and abs(o["pct"] - q["pct"]) <= ptol for o in refs): continue
                diff = "SENSEX: Kite %.2f (%+.2f%%) vs " % (q["last"], q["pct"]) + \
                       ", ".join("%s %.2f (%+.2f%%)" % (o["src"], o["last"], o["pct"]) for o in refs)
            else: diff = "SENSEX: no fresh second source"
            if ny:                                           # SENSEX and NIFTY move together: a wrong second source can't block alone
                gap = abs(ny["pct"] - q["pct"])
                if gap > 0.6: (hard if closing or gap > 1.2 else soft).append(
                    "%s; NIFTY %+.2f%% (Kite) - too far apart" % (diff, ny["pct"]))
                elif closing: soft.append(diff + "; in line with NIFTY %+.2f%%" % ny["pct"])
            else: hard.append("SENSEX: no second source")
            continue
        if nse_down: continue
        o = nq.get("Nifty 50" if n == "NIFTY 50" else n)
        if not o: hard.append("%s: not in NSE feed" % n); continue
        tol, ptol = (0.0005, 0.15) if closing else (0.004, 0.35)  # live market at the open: feeds are seconds apart
        if abs(o["last"] - q["last"]) / q["last"] > tol or abs(o["pct"] - q["pct"]) > ptol:
            msg = "%s: Kite %.2f (%+.2f%%) vs NSE %.2f (%+.2f%%)" % (n, q["last"], q["pct"], o["last"], o["pct"])
            (hard if abs(o["pct"] - q["pct"]) > (0.25 if closing else 0.6) else soft).append(msg)
    return hard, soft

def fmt_line(name, q):
    up = q["chg"] >= 0
    return f"{'🟢' if up else '🔴'} *{name}*: {q['last']:,.2f}  {'▲' if up else '▼'} {abs(q['chg']):,.2f} ({'+' if up else '−'}{abs(q['pct']):.2f}%)"

def maytapi_groups(cfg, needle):
    url = f"https://api.maytapi.com/api/{cfg['product_id']}/{cfg['phone_id']}/getGroups"
    rq = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA, "x-maytapi-key": cfg["token"]})
    with urllib.request.urlopen(rq, timeout=30) as r: d = json.loads(r.read().decode())
    n = needle.lower().replace(".", "").replace(" ", "")
    for g in d.get("data", []):
        nm = (g.get("name") or "")
        if n in nm.lower().replace(".", "").replace(" ", ""): print(g.get("id"), "|", nm)

def message(today, kq, title="Market Close"):
    sect = [kq[n] for n in KITE if n not in ("NIFTY 50", "SENSEX", "Nifty Bank") and n in kq] + ([kq["Nifty Bank"]] if "Nifty Bank" in kq else [])
    s = sorted(sect, key=lambda r: r["pct"], reverse=True)
    top, bot = s[:4], s[-4:][::-1]
    p = lambda r: f"{'+' if r['pct'] >= 0 else '−'}{abs(r['pct']):.2f}%"
    L = [f"{'🔔' if title == 'Market Open' else '📊'} *{title} — {today.strftime('%a, %d %b %Y')}*", ""] + \
        [fmt_line(lbl, kq[n]) for lbl, n in (("NIFTY 50", "NIFTY 50"), ("SENSEX", "SENSEX"), ("BANK NIFTY", "Nifty Bank")) if n in kq] + \
        ["", "🏆 *Top 4 sectors*"] + [f"{i+1}. {r['name']}  {p(r)}" for i, r in enumerate(top)] + ["", "🔻 *Bottom 4 sectors*"] + \
        [f"{i+1}. {r['name']}  {p(r)}" for i, r in enumerate(bot)] + ["", "_D.R. Brokers_"]
    return "\n".join(L)

def send(cfg, text):
    url = f"https://api.maytapi.com/api/{cfg['product_id']}/{cfg['phone_id']}/sendMessage"
    ok = 0
    for to in [x.strip() for x in cfg["to"].split(",") if x.strip()]:
        body = json.dumps({"to_number": to, "type": "text", "message": text}).encode()
        rq = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA, "x-maytapi-key": cfg["token"]})
        try:
            with urllib.request.urlopen(rq, timeout=30) as r: res = json.loads(r.read().decode() or "{}")
            if res.get("success", True): print("sent ->", "*" * (len(to) - 4) + to[-4:], "ok"); ok += 1
            else: print("FAILED ->", to[-4:], res.get("message", res))
        except urllib.error.HTTPError as e: print("FAILED ->", to[-4:], e.code, e.read()[:200])
        except Exception as e: print("FAILED ->", to[-4:], e)
        time.sleep(1)
    return ok

if __name__ == "__main__":
    if "--setup" in sys.argv: setup(); sys.exit(0)
    if "--groups" in sys.argv: maytapi_groups(json.load(open(CFG)), " ".join(sys.argv[sys.argv.index("--groups") + 1:])); sys.exit(0)
    if "--add-to" in sys.argv:
        c = json.load(open(CFG)); new = sys.argv[sys.argv.index("--add-to") + 1].strip()
        tos = [x.strip() for x in c.get("to", "").split(",") if x.strip()]
        if new not in tos: tos.append(new)
        c["to"] = ",".join(tos); json.dump(c, open(CFG, "w")); os.chmod(CFG, 0o600); print("recipients:", len(tos)); sys.exit(0)
    dry = "--dry-run" in sys.argv
    title = "Market Open" if "--open" in sys.argv else "Market Close"
    closing = title == "Market Close"
    tries = 1 if dry else 8                                 # retry every 90 s (~12 min) until every number matches
    for attempt in range(tries):
        today, kq, nq, nday, sx, yn = collect()
        if nday and nday != today and attempt == 0 and not dry:
            print(today, "- market closed today (last data %s), nothing sent" % nday); sys.exit(0)
        hard, soft = verify(today, kq, nq, nday, sx, yn, closing)
        bad = hard                                           # second-source trouble alone never blocks once retries are over
        if not hard and not soft: break
        if not bad and not closing and attempt >= 2: break   # open: send after ~3 min; close: use all retries first
        print(datetime.datetime.now(IST).strftime("%H:%M:%S"), "check failed:", "; ".join(hard + soft))
        if attempt < tries - 1: time.sleep(90)
    text = message(today, kq, title)
    print(text); print("\n(source: Zerodha Kite, %d indices; cross-checked vs NSE + Moneycontrol/Yahoo) checks: %s" % (len(kq), ("OK - all %d numbers match" % len(kq) if not soft else "OK with notes - " + "; ".join(soft)) if not bad else "FAILED - " + "; ".join(bad)))
    if dry: sys.exit(0)
    if not os.path.exists(CFG): sys.exit("No Maytapi settings yet - run:  python3 market_close.py --setup")
    cfg = json.load(open(CFG))
    if bad:                                                 # never send unverified numbers to the group
        if cfg.get("admin"):
            send(dict(cfg, to=cfg["admin"]), "⚠️ " + title + " message NOT sent to the group - data check failed:\n- " + "\n- ".join(bad) + "\n\n(Draft)\n" + text)
        sys.exit("not sent - data check failed")
    print("delivered to", send(cfg, text), "recipient(s)")
    if soft and cfg.get("admin"):
        send(dict(cfg, to=cfg["admin"]), "ℹ️ " + title + " sent to the group (Kite numbers). Cross-check notes:\n- " + "\n- ".join(soft))
