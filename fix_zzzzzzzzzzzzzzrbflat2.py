#!/usr/bin/env python3
# Picking "Range Breakout" in the Strategy box sets the Tue/Thu mode from the option's data-rb.
# Point it at the live rule (flat1500 = carry in, trade, flat at 15:00 on expiry day).
import io, os, sys, shutil
P = os.environ.get("BT_HTML", "backtester.html")
s = io.open(P, encoding="utf-8").read()
if "/*RBFLAT2*/" in s:
    print("Already fixed."); sys.exit(0)
a = '<option value="breakdown" data-rb="carry">'
if s.count(a) != 1:
    print("ABORT: anchor count %d != 1" % s.count(a)); sys.exit(1)
s = s.replace(a, '<option value="breakdown" data-rb="flat1500">')
s = s.replace("</body>", "<!-- /*RBFLAT2*/ -->\n</body>", 1)
shutil.copyfile(P, P + ".bakflat2")
io.open(P, "w", encoding="utf-8").write(s)
print("Range Breakout option -> flat1500.")
