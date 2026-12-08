#!/usr/bin/env python3
# Range Breakout Scenario box: add "As traded live - flat at 3:00 PM on expiry day" (rb:flat1500) as the
# first choice, and switch an old saved "Exit at 3:25 PM" choice to it once.
import io, os, sys, shutil
P = os.environ.get("BT_HTML", "backtester.html")
s = io.open(P, encoding="utf-8").read()
if "/*RBFLAT3*/" in s:
    print("Already fixed."); sys.exit(0)
def rep(a, b):
    global s
    if s.count(a) != 1:
        print("ABORT: anchor count %d != 1: %s" % (s.count(a), a[:80])); sys.exit(1)
    s = s.replace(a, b)
rep("    breakdown: [['rb:carry','Exit at 3:25 PM'],",
    "    breakdown: [['rb:flat1500','As traded live \\u2014 carry in, flat at 3:00 PM on expiry day'], ['rb:carry','Exit at 3:25 PM'],")
rep("/*SCENARIO*/\n(function(){\n",
    "/*SCENARIO*/\n(function(){\n  try { if (!localStorage.getItem('bt_rbflat_scen')) { localStorage.removeItem('bt_scen_breakdown'); localStorage.setItem('bt_rbflat_scen', '1'); } } catch(e){}   /*RBFLAT3*/\n")
shutil.copyfile(P, P + ".bakflat3")
io.open(P, "w", encoding="utf-8").write(s)
print("Range Breakout scenario: live (flat 3 PM) added as default.")
