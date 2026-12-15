#!/usr/bin/env python3
# Realism: (1) gap-aware stop fills, (2) realistic default costs and capital.
# (1) When a bar jumps over the stop (overnight gap / spike), a short is filled at max(stop, that bar's LOW)
#     instead of exactly at the stop; a long reverse stop at min(stop, bar HIGH). Applies to Timed straddle (S1),
#     Range Breakout (RB, incl. live), Sell-below-low (S2), Day-high straddle (S3) and the S1 grid.
#     (Patched into the page at deploy, so the server engine uses it too. seller_strats.js in the repo is the pre-fix text.)
# (2) Defaults: brokerage+charges ₹75 per lot round trip, slippage 2 pts, capital ₹10,00,000 (editable on the page).
import io, os, sys
P = os.environ.get("BT_HTML", "backtester.html")
if not os.path.exists(P): print("backtester.html not found"); sys.exit(1)
h = io.open(P, encoding="utf-8").read(); n = 0
R = [
  # page engines: RB (runLegBreakdown) and S1 (runLegPctSL)
  ("trades.push({reason:'SL', et, ep, xt:r.time, xp:slLevel, pnl:(ep - slLevel) * lot, fills});",
   "{ const xf = Math.max(slLevel, lp); trades.push({reason:'SL', et, ep, xt:r.time, xp:xf, pnl:(ep - xf) * lot, fills}); }   /*GAPFILL*/"),
  ("trades.push({reason:'SL', et, ep, xt:r.time, xp:slP, pnl:(ep - slP) * lot, fills});",
   "{ const xf = Math.max(slP, lp); trades.push({reason:'SL', et, ep, xt:r.time, xp:xf, pnl:(ep - xf) * lot, fills}); }   /*GAPFILL*/"),
  # S2 short stop, reverse entry price, reverse long stop
  ("out.push({ side: 'S', et, ep, xt: r.time, xd: r.dt, xp: sl, reason: 'SL', pnl: (ep - sl) * lot });\n          if (revMode === 'off') { st = 'done'; break; }\n          st = 'long'; ep = sl; et = r.time;",
   "const xf = Math.max(sl, r.l); /*GAPFILL*/\n          out.push({ side: 'S', et, ep, xt: r.time, xd: r.dt, xp: xf, reason: 'SL', pnl: (ep - xf) * lot });\n          if (revMode === 'off') { st = 'done'; break; }\n          st = 'long'; ep = xf; et = r.time;"),
  ("if (r.l <= stop) { out.push({ side: 'B', et, ep, xt: r.time, xd: r.dt, xp: stop, reason: 'REV-SL', pnl: (stop - ep) * lot }); st = 'done'; break; }",
   "if (r.l <= stop) { const xf = Math.min(stop, r.h); out.push({ side: 'B', et, ep, xt: r.time, xd: r.dt, xp: xf, reason: 'REV-SL', pnl: (xf - ep) * lot }); st = 'done'; break; }   /*GAPFILL*/"),
  # S3
  ("out.push({ side: 'S', et, ep, xt: r.time, xd: r.dt, xp: sl, reason: tag, pnl: (ep - sl) * lot });",
   "{ const xf = Math.max(sl, r.l); out.push({ side: 'S', et, ep, xt: r.time, xd: r.dt, xp: xf, reason: tag, pnl: (ep - xf) * lot }); }   /*GAPFILL*/"),
  # S1 grid: first bar that crosses each stop, filled at max(stop, that bar's low)
  ("""            const i0 = L.idx[tm], ep = L.ser[i0].p, mx = L.suf[i0 + 1], lastP = L.ser[L.ser.length - 1].p;
            for (let si = 0; si < sls.length; si++) {
              const sl = ep * (1 + sls[si]);
              const pnl = (mx >= sl) ? (ep - sl) : (ep - lastP);""",
   """            const i0 = L.idx[tm], ep = L.ser[i0].p, lastP = L.ser[L.ser.length - 1].p;   /*GAPFILL*/
            const fill = new Array(sls.length).fill(null); let kk = 0;
            for (let ii = i0 + 1; ii < L.ser.length && kk < sls.length; ii++) { const bb = L.ser[ii]; while (kk < sls.length && bb.h >= ep * (1 + sls[kk])) { fill[kk] = Math.max(ep * (1 + sls[kk]), bb.l); kk++; } }
            for (let si = 0; si < sls.length; si++) {
              const pnl = (fill[si] != null) ? (ep - fill[si]) : (ep - lastP);"""),
  # defaults
  ('<input type="number" id="brokerage" value="1" min="0" step="1">', '<input type="number" id="brokerage" value="75" min="0" step="1">'),
  ('<input type="number" id="slippage" value="1" min="0" step="0.5">', '<input type="number" id="slippage" value="2" min="0" step="0.5">'),
  ('<input type="number" id="capital" value="200000" min="10000" step="10000">', '<input type="number" id="capital" value="1000000" min="10000" step="10000">'),
]
for a, b in R:
    c = h.count(a)
    if c: h = h.replace(a, b); n += c
    else: print("not found (already applied or changed):", a[:70].replace("\n", " "))
io.open(P, "w", encoding="utf-8").write(h)
print("gap-aware stops + realistic defaults:", n, "replacements")
