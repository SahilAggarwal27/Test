#!/usr/bin/env python3
# Default strikes as traded live (contract notes, Nov-Dec 2026): CE one strike above ATM, PE at ATM.
import io, os, sys, shutil
P = os.environ.get("BT_HTML", "backtester.html")
s = io.open(P, encoding="utf-8").read()
if "/*LIVESTRIKE*/" in s:
    print("Already fixed."); sys.exit(0)
a = '    <select id="ceOffset">\n      <option value="0" selected>ATM</option>\n      <option value="1">ATM + 1</option>'
if s.count(a) != 1:
    print("ABORT: anchor count %d != 1" % s.count(a)); sys.exit(1)
s = s.replace(a, '    <select id="ceOffset"><!-- /*LIVESTRIKE*/ -->\n      <option value="0">ATM</option>\n      <option value="1" selected>ATM + 1 (live)</option>')
shutil.copyfile(P, P + ".baklivestrike")
io.open(P, "w", encoding="utf-8").write(s)
print("CE strike default -> ATM + 1 (live).")
