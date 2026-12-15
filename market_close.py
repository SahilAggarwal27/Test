#!/usr/bin/env python3
# Daily market-close WhatsApp (via Maytapi): NIFTY + SENSEX close with up/down, top 4 and bottom 4 sector indices.
#   python3 market_close.py --setup     one-time: asks for Maytapi product id, phone id, API token (hidden) and numbers
#   python3 market_close.py --dry-run   print today's message, send nothing
#   python3 market_close.py             build and send the close message (cron 15:31 IST, Mon-Fri; skips market holidays)
#   python3 market_close.py --open      same message titled "Market Open" (cron 09:16 IST)
#   python3 market_close.py --groups D R    list your WhatsApp groups whose name contains "D R" (ids to add)
#   python3 market_close.py --add-to ID     add a number / group id to the recipients
# Data: NSE allIndices (official closes, all sectoral indices); SENSEX from Yahoo (^BSESN). Yahoo fallback for NSE.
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
    d = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range=5d&interval=1d"))
    r = d["chart"]["result"][0]; closes = [c for c in r["indicators"]["quote"][0]["close"] if c is not None]
    ts = [t for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None]
    last, prev = closes[-1], closes[-2]
    day = datetime.datetime.fromtimestamp(ts[-1], IST).date()
    return day, {"last": last, "chg": last - prev, "pct": (last - prev) / prev * 100}

YSECT = {"Nifty Bank": "^NSEBANK", "Nifty IT": "^CNXIT", "Nifty Auto": "^CNXAUTO", "Nifty Pharma": "^CNXPHARMA", "Nifty FMCG": "^CNXFMCG",
         "Nifty Metal": "^CNXMETAL", "Nifty Realty": "^CNXREALTY", "Nifty Energy": "^CNXENERGY", "Nifty Media": "^CNXMEDIA",
         "Nifty PSU Bank": "^CNXPSUBANK", "Nifty Financial Services": "NIFTY_FIN_SERVICE.NS", "Nifty Infrastructure": "^CNXINFRA"}

def collect():
    today = datetime.datetime.now(IST).date(); src = "NSE"
    try:
        day, nifty, sect = nse_all()
        if not nifty or len(sect) < 8: raise RuntimeError("NSE data incomplete")
    except Exception as e:
        print("NSE failed (%s) - using Yahoo" % e); src = "Yahoo"
        day, n = yahoo("^NSEI"); nifty = {"name": "Nifty 50", **n}; sect = []
        for nm, s in YSECT.items():
            try: d2, v = yahoo(s); sect.append({"name": nm, **v})
            except Exception: pass
    sday, sx = yahoo("^BSESN")
    return today, day, src, nifty, {"name": "Sensex", **sx}, sect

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

def message(today, nifty, sensex, sect, title="Market Close"):
    s = sorted(sect, key=lambda r: r["pct"], reverse=True)
    top, bot = s[:4], s[-4:][::-1]
    p = lambda r: f"{'+' if r['pct'] >= 0 else '−'}{abs(r['pct']):.2f}%"
    L = [f"{'🔔' if title == 'Market Open' else '📊'} *{title} — {today.strftime('%a, %d %b %Y')}*", "", fmt_line("NIFTY 50", nifty), fmt_line("SENSEX", sensex), "",
         "🏆 *Top 4 sectors*"] + [f"{i+1}. {r['name']}  {p(r)}" for i, r in enumerate(top)] + ["", "🔻 *Bottom 4 sectors*"] + \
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
    today, day, src, nifty, sensex, sect = collect()
    if day and day != today and not dry:
        print(today, "- market closed today (last data %s), nothing sent" % day); sys.exit(0)
    text = message(today, nifty, sensex, sect, title)
    print(text); print("\n(data: %s, %d sector indices)" % (src, len(sect)))
    if dry: sys.exit(0)
    if not os.path.exists(CFG): sys.exit("No Maytapi settings yet - run:  python3 market_close.py --setup")
    print("delivered to", send(json.load(open(CFG)), text), "recipient(s)")
