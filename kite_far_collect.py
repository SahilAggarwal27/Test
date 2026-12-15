#!/usr/bin/env python3
# Daily (16:10 IST Mon-Fri) Kite minute candles for the expiry compare: Current week, Next week, Next-next week
# and Monthly contracts of NIFTY + SENSEX, ATM band like kite_eod_collect.py. Written to far_expiry/YYYY-MM.csv
# (kept permanently - NOT trimmed, NOT added to master_pq, so normal backtests are untouched). The server engine
# reads these files only for "Compare expiries" runs.
#   python3 kite_far_collect.py              -> today
#   python3 kite_far_collect.py 2026-12-15   -> a specific date (only contracts still listed on Kite)
import sys, csv, os, subprocess, datetime as dt
from pathlib import Path
sys.path.insert(0, "/root/kite")
import kite_eod_collect as K

BASE = Path("/root/kite"); OUT = BASE / "far_expiry"
HDR = ["instrument", "datetime", "spot", "strike", "expiry", "ce_ltp", "ce_o", "ce_h", "ce_l", "pe_ltp", "pe_o", "pe_h", "pe_l"]
WANT = ("NIFTY", "SENSEX")


def targets(exps):
    """W1, W2, W3 + the monthly (nearest expiry that is the last one of its calendar month)."""
    exps = sorted(set(exps))
    t = set(exps[:3])
    for e in exps:
        if not any(o > e and (o.year, o.month) == (e.year, e.month) for o in exps):
            t.add(e); break
    return sorted(t)


def main():
    date = dt.datetime.strptime(sys.argv[1], "%Y-%m-%d").date() if len(sys.argv) > 1 else dt.date.today()
    d0 = dt.datetime.combine(date, dt.time(9, 0)); d1 = dt.datetime.combine(date, dt.time(15, 40))
    print(f"far-expiry collect for {date}")
    kite = K.get_kite()
    out = []
    for name, exch, spot_sym, step, nside, out_name in K.INDICES:
        if out_name not in WANT: continue
        se, sy = spot_sym.split(":")
        itok = K.find_index_token(kite, se, sy)
        if not itok: print(f"[{name}] no index token; skip"); continue
        spot_map = {c["date"].strftime("%Y-%m-%d %H:%M"): c["close"] for c in K.hist(kite, itok, d0, d1)}
        if not spot_map: print(f"[{name}] no spot for {date} (holiday?); skip"); continue
        smin = min(spot_map.values()); smax = max(spot_map.values())
        opts = [i for i in kite.instruments(exch) if i["name"] == name and i["instrument_type"] in ("CE", "PE")
                and i["expiry"] and i["expiry"] >= date]
        if not opts: print(f"[{name}] no listed options; skip"); continue
        lo = smin - (nside + 3) * step; hi = smax + (nside + 3) * step
        for exp in targets([i["expiry"] for i in opts]):
            band = [i for i in opts if i["expiry"] == exp and lo <= i["strike"] <= hi]
            acc = {}
            for ins in band:
                for c in K.hist(kite, ins["instrument_token"], d0, d1):
                    k = (c["date"].strftime("%Y-%m-%d %H:%M"), ins["strike"])
                    acc.setdefault(k, {"ce": None, "pe": None})["ce" if ins["instrument_type"] == "CE" else "pe"] = c
                K.time.sleep(0.34)
            n0 = len(out)
            for (ts, s), v in sorted(acc.items()):
                sp = spot_map.get(ts)
                if sp is not None and abs(s - sp) > (nside + 3) * step: continue
                ce, pe = v["ce"], v["pe"]
                g = lambda c, f: c[f] if c else ""
                out.append([out_name, ts, sp if sp is not None else "", s, exp.isoformat(),
                            g(ce, "close"), g(ce, "open"), g(ce, "high"), g(ce, "low"),
                            g(pe, "close"), g(pe, "open"), g(pe, "high"), g(pe, "low")])
            print(f"[{name}] exp {exp}: {len(band)} contracts, {len(out) - n0} rows")
    if not out: print("nothing collected"); return
    OUT.mkdir(exist_ok=True)
    f = OUT / f"{date:%Y-%m}.csv"
    keep = []
    if f.exists():   # re-run safe: replace this date's rows
        with open(f, newline="") as fh:
            r = csv.reader(fh); next(r, None)
            keep = [row for row in r if len(row) > 1 and row[1][:10] != date.isoformat()]
    with open(f, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(HDR); w.writerows(keep); w.writerows(out)
    print(f"wrote {len(out)} rows -> {f}")


if __name__ == "__main__":
    main()
    cron = "10 16 * * 1-5 cd /root/kite && /usr/bin/python3 kite_far_collect.py >> /root/kite/far_collect.log 2>&1"
    cur = subprocess.run("crontab -l", shell=True, capture_output=True, text=True).stdout
    if "kite_far_collect.py" not in cur:
        subprocess.run("crontab -", shell=True, input=cur.rstrip("\n") + "\n" + cron + "\n", text=True)
        print("daily cron installed (16:10 Mon-Fri)")
