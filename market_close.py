#!/usr/bin/env python3
# Daily market-close WhatsApp (via Maytapi): NIFTY + SENSEX + BANK NIFTY close with up/down, top 4 and bottom 4 sector indices.
#   python3 market_close.py --setup     one-time: asks for Maytapi product id, phone id, API token (hidden) and numbers
#   python3 market_close.py --dry-run   print today's message, send nothing
#   python3 market_close.py             build, CHECK and send the close message (cron 15:36 IST, Mon-Fri; skips market holidays)
#                                       checks: every Kite number matches NSE (0.05%) / Yahoo for SENSEX (0.15%), today's data,
#                                       no 0.00 change, sane moves; retries ~12 min; if still wrong -> NOT sent to the group, warning to cfg "admin"
#   python3 market_close.py --open      same message titled "Market Open" (cron 09:16 IST)
#   python3 market_close.py --groups D R    list your WhatsApp groups whose name contains "D R" (ids to add)
#   python3 market_close.py --add-to ID     add a number / group id to the recipients
# Data: Zerodha Kite quotes (all 16 indices). Every number is cross-checked: NSE allIndices (NIFTY, BANK NIFTY, sectors), Yahoo (SENSEX).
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
    # live price + previous close from the chart meta (the daily-bar list can repeat yesterday's bar near the close)
    d = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range=1d&interval=1m"))
    m = d["chart"]["result"][0]["meta"]
    last = float(m["regularMarketPrice"]); prev = float(m.get("chartPreviousClose") or m.get("previousClose"))
    at = datetime.datetime.fromtimestamp(int(m["regularMarketTime"]), IST)
    return at.date(), {"last": last, "chg": last - prev, "pct": (last - prev) / prev * 100, "at": at}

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
    """Returns today, kite quotes {name: q}, NSE quotes {name: q} (cross-check), NSE data day, Yahoo SENSEX (cross-check)."""
    today = datetime.datetime.now(IST).date()
    kq, nq, nday, ysx = {}, {}, None, None
    try: kq = kite_all()
    except Exception as e: print("Kite failed:", e)
    try:
        nday, nifty, sect = nse_all()
        for r in ([nifty] if nifty else []) + sect: nq[r["name"]] = r
    except Exception as e: print("NSE failed:", e)
    try: ysx = yahoo("^BSESN")[1]
    except Exception as e: print("Yahoo failed:", e)
    return today, kq, nq, nday, ysx

def verify(today, kq, nq, nday, ysx, closing=True):
    """Every number in the message comes from Kite and must match a second source. Returns a list of problems (empty = OK)."""
    bad = []
    need = list(KITE)
    miss = [n for n in need if n not in kq]
    if miss: bad.append("Kite missing: " + ", ".join(miss))
    if nday != today: bad.append("NSE cross-check data is not from today (%s)" % nday)
    for n in need:
        if n not in kq: continue
        q = kq[n]
        if abs(q["pct"]) > 8: bad.append("%s move %.2f%% looks wrong" % (n, q["pct"]))
        if abs(q["chg"]) < 0.005: bad.append("%s change is 0.00 - not updated" % n)
        if n == "SENSEX":
            o = ysx
            if not o: bad.append("SENSEX: no second source"); continue
            tol = 0.0015 if closing else 0.003               # Yahoo's BSE feed can lag a few points
        else:
            o = nq.get("Nifty 50" if n == "NIFTY 50" else n)
            if not o: bad.append("%s: not in NSE feed" % n); continue
            tol = 0.0005 if closing else 0.002               # live market at 9:16: feeds are seconds apart
        if abs(o["last"] - q["last"]) / q["last"] > tol or abs(o["pct"] - q["pct"]) > 0.15:
            bad.append("%s: Kite %.2f (%+.2f%%) vs %s %.2f (%+.2f%%)" % (n, q["last"], q["pct"], "Yahoo" if n == "SENSEX" else "NSE", o["last"], o["pct"]))
    return bad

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
        today, kq, nq, nday, ysx = collect()
        if nday and nday != today and attempt == 0 and not dry:
            print(today, "- market closed today (last data %s), nothing sent" % nday); sys.exit(0)
        bad = verify(today, kq, nq, nday, ysx, closing)
        if not bad: break
        print(datetime.datetime.now(IST).strftime("%H:%M:%S"), "check failed:", "; ".join(bad))
        if attempt < tries - 1: time.sleep(90)
    text = message(today, kq, title)
    print(text); print("\n(source: Zerodha Kite, %d indices; cross-checked vs NSE + Yahoo) checks: %s" % (len(kq), "OK - all %d numbers match" % len(kq) if not bad else "FAILED - " + "; ".join(bad)))
    if dry: sys.exit(0)
    if not os.path.exists(CFG): sys.exit("No Maytapi settings yet - run:  python3 market_close.py --setup")
    cfg = json.load(open(CFG))
    if bad:                                                 # never send unverified numbers to the group
        if cfg.get("admin"):
            send(dict(cfg, to=cfg["admin"]), "⚠️ " + title + " message NOT sent to the group - data check failed:\n- " + "\n- ".join(bad) + "\n\n(Draft)\n" + text)
        sys.exit("not sent - data check failed")
    print("delivered to", send(cfg, text), "recipient(s)")
