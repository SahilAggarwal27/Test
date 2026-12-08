#!/usr/bin/env python3
# Range Breakout sweep: add "SL hits" and "SL %" (SL hits / trades) columns.
import io, os, sys, shutil
P = os.environ.get("BT_HTML", "backtester.html")
s = io.open(P, encoding="utf-8").read()
if "/*SWEEPSL*/" in s:
    print("Already fixed."); sys.exit(0)
def rep(a, b):
    global s
    if s.count(a) != 1:
        print("ABORT: anchor count %d != 1: %s" % (s.count(a), a[:80])); sys.exit(1)
    s = s.replace(a, b)
rep("results.push({refEnd, net, days, winPct: days?(wins/days*100):0, trades:r.trades.length});",
    "results.push({refEnd, net, days, winPct: days?(wins/days*100):0, trades:r.trades.length, sl:r.trades.filter(t=>t.reason==='SL').length});   /*SWEEPSL*/")
JS = r"""
window.addEventListener('load', function(){   // after every other script (the sweep view is redefined later in the page)
  const _r = renderSweep;
  renderSweep = function(results, base){
    _r(results, base);
    const tb = document.querySelector('#main table'); if (!tb) return;
    const hr = tb.querySelector('thead tr');
    if (hr) hr.insertAdjacentHTML('beforeend', '<th class="center">SL hits</th><th class="center">SL %</th>');
    tb.querySelectorAll('tbody tr').forEach((tr, i) => {
      const r = results[i]; if (!r) return;
      const pct = (r.sl != null && r.trades) ? Math.round(r.sl / r.trades * 100) + '%' : '-';
      tr.insertAdjacentHTML('beforeend', '<td class="center">' + (r.sl != null ? r.sl : '-') + '</td><td class="center">' + pct + '</td>');
    });
  };
});
"""
rep("</body>", "<script>" + JS + "</script>\n</body>")
shutil.copyfile(P, P + ".baksweepsl")
io.open(P, "w", encoding="utf-8").write(s)
print("Sweep: SL hits column added.")
