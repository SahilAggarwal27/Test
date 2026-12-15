#!/usr/bin/env python3
# Daily market-close WhatsApp (via Maytapi): NIFTY + SENSEX + BANK NIFTY close with up/down, top 4 and bottom 4 sector indices.
#   python3 market_close.py --setup     one-time: asks for Maytapi product id, phone id, API token (hidden) and numbers
#   python3 market_close.py --dry-run   print today's message, send nothing
#   python3 market_close.py             build, CHECK and send the close message (cron 15:36 IST, Mon-Fri; skips market holidays)
#                                       checks: today's data, quotes after the close, no 0.00 change, NIFTY NSE vs Yahoo within 0.3%,
#                                       sane moves; retries ~12 min; if still wrong -> NOT sent to the group, warning to cfg "admin"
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
    # live price + previous close from the chart meta (the daily-bar list can repeat yesterday's bar near the close)
    d = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range=1d&interval=1m"))
    m = d["chart"]["result"][0]["meta"]
    last = float(m["regularMarketPrice"]); prev = float(m.get("chartPreviousClose") or m.get("previousClose"))
    at = datetime.datetime.fromtimestamp(int(m["regularMarketTime"]), IST)
    return at.date(), {"last": last, "chg": last - prev, "pct": (last - prev) / prev * 100, "at": at}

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

def verify(today, day, nifty, sensex, sect, closing):
    """Sanity checks before anything is sent. Returns a list of problems (empty = OK)."""
    bad = []
    now = datetime.datetime.now(IST)
    if day != today: bad.append("NSE data is not from today (%s)" % day)
    if sensex["at"].date() != today: bad.append("SENSEX quote is not from today")
    if closing and (sensex["at"].hour, sensex["at"].minute) < (15, 29): bad.append("SENSEX quote is from %s, before the close" % sensex["at"].strftime("%H:%M"))
    if not closing and (now - sensex["at"]).total_seconds() > 600: bad.append("SENSEX quote is stale (%s)" % sensex["at"].strftime("%H:%M"))
    for nm, q in (("NIFTY", nifty), ("SENSEX", sensex)):
        if abs(q["pct"]) > 8: bad.append("%s move %.2f%% looks wrong" % (nm, q["pct"]))
        if abs(q["chg"]) < 0.005: bad.append("%s change is exactly 0.00 - quote not updated" % nm)
    try:                                                    # cross-check NIFTY: NSE vs Yahoo
        _, yn = yahoo("^NSEI")
        if abs(yn["last"] - nifty["last"]) / nifty["last"] > 0.003: bad.append("NIFTY differs between NSE (%.2f) and Yahoo (%.2f)" % (nifty["last"], yn["last"]))
    except Exception as e: bad.append("could not cross-check NIFTY (%s)" % e)
    if (nifty["pct"] > 0.4 and sensex["pct"] < -0.4) or (nifty["pct"] < -0.4 and sensex["pct"] > 0.4): bad.append("NIFTY and SENSEX moved in opposite directions")
    if len(sect) < 8: bad.append("only %d sector indices" % len(sect))
    bank = next((r for r in sect if r["name"].lower() == "nifty bank"), None)
    if not bank: bad.append("BANK NIFTY missing")
    elif abs(bank["pct"]) > 8 or abs(bank["chg"]) < 0.005: bad.append("BANK NIFTY change looks wrong (%.2f)" % bank["chg"])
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

def message(today, nifty, sensex, sect, title="Market Close"):
    bank = next((r for r in sect if r["name"].lower() == "nifty bank"), None)
    s = sorted(sect, key=lambda r: r["pct"], reverse=True)
    top, bot = s[:4], s[-4:][::-1]
    p = lambda r: f"{'+' if r['pct'] >= 0 else '−'}{abs(r['pct']):.2f}%"
    L = [f"{'🔔' if title == 'Market Open' else '📊'} *{title} — {today.strftime('%a, %d %b %Y')}*", "", fmt_line("NIFTY 50", nifty), fmt_line("SENSEX", sensex)] + \
        ([fmt_line("BANK NIFTY", bank)] if bank else []) + ["",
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
    closing = title == "Market Close"
    tries = 1 if dry else 8                                 # retry every 90 s (~12 min) until the numbers check out
    for attempt in range(tries):
        today, day, src, nifty, sensex, sect = collect()
        if day and day != today and attempt == 0 and not dry:
            print(today, "- market closed today (last data %s), nothing sent" % day); sys.exit(0)
        bad = verify(today, day, nifty, sensex, sect, closing)
        if not bad: break
        print(datetime.datetime.now(IST).strftime("%H:%M:%S"), "check failed:", "; ".join(bad))
        if attempt < tries - 1: time.sleep(90)
    text = message(today, nifty, sensex, sect, title)
    print(text); print("\n(data: %s, %d sector indices) checks: %s" % (src, len(sect), "OK" if not bad else "FAILED - " + "; ".join(bad)))
    if dry: sys.exit(0)
    if not os.path.exists(CFG): sys.exit("No Maytapi settings yet - run:  python3 market_close.py --setup")
    cfg = json.load(open(CFG))
    if bad:                                                 # never send unverified numbers to the group
        if cfg.get("admin"):
            send(dict(cfg, to=cfg["admin"]), "⚠️ " + title + " message NOT sent to the group - data check failed:\n- " + "\n- ".join(bad) + "\n\n(Draft)\n" + text)
        sys.exit("not sent - data check failed")
    print("delivered to", send(cfg, text), "recipient(s)")
