#!/usr/bin/env python3
# Range Breakout as traded live:
#  1) New Tue/Thu option rbExpMode = 'flat1500': the previous day's position carries in as usual,
#     the expiry-day 10:03 entry is taken, and everything on the expiring contract is squared at 15:00
#     (nothing carried past expiry). Made the default.
#  2) "Run Backtest" for Range Breakout uses the page engine (same code as Run Sweep, current lot sizes
#     e.g. NIFTY 65, expiry-day modes). The old /backtest server path ignored the expiry-day setting and
#     used NIFTY lot 75, so Run and Sweep gave opposite answers.
import io, os, sys, shutil
P = os.environ.get("BT_HTML", "backtester.html")
s = io.open(P, encoding="utf-8").read()
if "/*RBFLAT1500*/" in s:
    print("Already fixed."); sys.exit(0)

def rep(a, b):
    global s
    if s.count(a) != 1:
        print("ABORT: anchor count %d != 1: %s" % (s.count(a), a[:90])); sys.exit(1)
    s = s.replace(a, b)

# 1a) carry mode: expiry-day entry squares at 15:00
rep("          if (expToday) sqTo = (rbx === 'roll14' || rbx === 'sq14') ? rbRollM : exitMin;",
    "          if (expToday) sqTo = (rbx === 'roll14' || rbx === 'sq14') ? rbRollM : (rbx === 'flat1500' ? parseTime('15:00') : exitMin);   /*RBFLAT1500*/")
# 1b) same-day mode on expiry day
rep("          return tm > refEndMin && tm <= (((rbx === 'roll14' || rbx === 'sq14') && rbIsExp(date)) ? rbRollM : exitMin);",
    "          return tm > refEndMin && tm <= (((rbx === 'roll14' || rbx === 'sq14') && rbIsExp(date)) ? rbRollM : ((rbx === 'flat1500' && rbIsExp(date)) ? parseTime('15:00') : exitMin));")
# 1c) dropdown option, selected by default
rep('<option value="roll14">',
    '<option value="flat1500" selected>Live: carry in, trade, flat at 15:00 on expiry day</option>\n        <option value="roll14">')

# 2) Range Breakout: skip the old /backtest server engine -> page engine
rep("    const res = await fetch('/backtest', { method:'POST'",
    "    if (params.strategy === 'breakdown') throw new Error('rb-local');   // page engine for Range Breakout\n"
    "    const res = await fetch('/backtest', { method:'POST'")

# 1d) switch saved choices to the live mode once (later choices are remembered as usual)
rep("</script>\n</body>", r"""
(function(){   /*RBFLATDEFAULT*/
  const el = document.getElementById('rbExpMode'); if (!el) return;
  try { if (!localStorage.getItem('bt_rbflat_once')) { el.value = 'flat1500'; localStorage.setItem('bt_rbExpMode', 'flat1500'); localStorage.setItem('bt_rbflat_once', '1'); } } catch(e){ el.value = 'flat1500'; }
})();
</script>
</body>""")

shutil.copyfile(P, P + ".bakflat")
io.open(P, "w", encoding="utf-8").write(s)
print("Range Breakout: flat at 15:00 on expiry day + Run uses page engine.")
