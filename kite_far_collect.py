#!/usr/bin/env python3
# Daily (16:10 IST Mon-Fri) Kite minute candles for the expiry compare: Current week, Next week, Next-next week
# and Monthly contracts of NIFTY + SENSEX, ATM band like kite_eod_collect.py. Written to far_expiry/YYYY-MM.csv
# (kept permanently - NOT trimmed, NOT added to master_pq, so normal backtests are untouched). The server engine
# reads these files only for "Compare expiries" runs.
#   python3 kite_far_collect.py              -> today
#   python3 kite_far_collect.py 2026-12-15   -> a specific date
#   python3 kite_far_collect.py backfill 2026-12-01 2026-12-14
#       -> past days: Current week from kite_ohlc_data.csv (31-day file), Next / Next-next / Monthly from Kite
#          for those contracts that are still listed (Kite has no data for expired contracts)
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


DOW = {"NIFTY": 1, "SENSEX": 3}   # weekly expiry weekday since Sep-2025 (Mon=0): NIFTY Tue, SENSEX Thu


def cal_targets(date, wd):
    """Calendar W1, W2, W3 and monthly expiry dates for a past day (before holiday shifts)."""
    w1 = date + dt.timedelta(days=(wd - date.weekday()) % 7)
    t = [w1, w1 + dt.timedelta(7), w1 + dt.timedelta(14)]
    m = date
    for _ in range(2):
        last = (dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1) - dt.timedelta(1))
        last -= dt.timedelta(days=(last.weekday() - wd) % 7)
        if last >= date: t.append(last); break
        m = last + dt.timedelta(7)
    return t


def ohlc_w1(date, out_name, step, nside):
    """Current-week rows (with their expiry) for a past day from the 31-day kite_ohlc_data.csv."""
    rows = []
    if not K.OHLC_FILE.exists(): return rows
    with open(K.OHLC_FILE, newline="") as fh:
        r = csv.reader(fh); h = next(r, None)
        if not h or h[:5] != HDR[:5]: return rows
        for row in r:
            if len(row) >= 13 and row[0] == out_name and row[1][:10] == date.isoformat() and row[4]:
                try:
                    if row[2] and abs(float(row[3]) - float(row[2])) > (nside + 3) * step: continue
                except ValueError: continue
                rows.append([out_name, row[1][:16]] + row[2:13])
    return rows


def collect(kite, date, past=False):
    d0 = dt.datetime.combine(date, dt.time(9, 0)); d1 = dt.datetime.combine(date, dt.time(15, 40))
    print(f"far-expiry collect for {date}" + (" (backfill)" if past else ""))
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
        listed = sorted({i["expiry"] for i in opts})
        if past:
            w1 = ohlc_w1(date, out_name, step, nside); out += w1
            print(f"[{name}] current week from 31-day file: {len(w1)} rows")
            want = []
            for c in cal_targets(date, DOW[name])[1:]:
                m = [e for e in listed if abs((e - c).days) <= 3]
                if m and m[0] not in want: want.append(m[0])
                elif not m: print(f"[{name}] {c}: contract expired - Kite has no data")
        else:
            want = targets(listed)
        for exp in want:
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
    save(date, out)


def save(date, out):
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


def main():
    kite = K.get_kite()
    if len(sys.argv) > 3 and sys.argv[1] == "backfill":
        a = dt.datetime.strptime(sys.argv[2], "%Y-%m-%d").date(); b = dt.datetime.strptime(sys.argv[3], "%Y-%m-%d").date()
        d = a
        while d <= b:
            if d.weekday() < 5 and d < dt.date.today(): collect(kite, d, past=True)
            d += dt.timedelta(1)
        return
    collect(kite, dt.datetime.strptime(sys.argv[1], "%Y-%m-%d").date() if len(sys.argv) > 1 else dt.date.today())


if __name__ == "__main__":
    main()
    cron = "10 16 * * 1-5 cd /root/kite && /usr/bin/python3 kite_far_collect.py >> /root/kite/far_collect.log 2>&1"
    cur = subprocess.run("crontab -l", shell=True, capture_output=True, text=True).stdout
    if "kite_far_collect.py" not in cur:
        subprocess.run("crontab -", shell=True, input=cur.rstrip("\n") + "\n" + cron + "\n", text=True)
        print("daily cron installed (16:10 Mon-Fri)")
