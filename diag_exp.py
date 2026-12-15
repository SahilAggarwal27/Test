#!/usr/bin/env python3
# Read-only: which expiries exist in master_pq per index per day (W1/W2/W3/monthly available?)
import duckdb
PQ = "/root/kite/master_pq"
idx = f"read_parquet('{PQ}/*/*.parquet', hive_partitioning=true, union_by_name=true)"
DAYS = ["2017-06-14", "2019-06-12", "2021-06-16", "2023-06-14", "2024-06-12", "2025-06-11", "2026-06-10", "2026-12-11"]
con = duckdb.connect()
for d in DAYS:
    rows = con.execute(f"""SELECT instrument, expiry, count(*) n FROM {idx}
                           WHERE substr(datetime,1,10) = ? GROUP BY 1,2 ORDER BY 1,2""", [d]).fetchall()
    print(f"\n{d}:")
    if not rows: print("  (no data)"); continue
    cur = None
    for inst, exp, n in rows:
        if inst != cur: print(f"  {inst}:"); cur = inst
        print(f"     {exp}  rows={n}")
# How many distinct expiries per index-day, across the whole history (summary by year)
print("\nAvg distinct expiries per index-day, by year:")
for inst, yr, avg, mx in con.execute(f"""SELECT instrument, substr(datetime,1,4) y, round(avg(k),2), max(k) FROM (
        SELECT instrument, substr(datetime,1,10) d, substr(datetime,1,4) datetime, count(DISTINCT expiry) k FROM {idx} GROUP BY 1,2,3)
        GROUP BY 1,2 ORDER BY 1,2""").fetchall():
    print(f"  {inst} {yr}: avg {avg}, max {mx}")
