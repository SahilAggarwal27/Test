#!/usr/bin/env python3
# Seller strategies (S1 entry-time x SL% grid, S2 sell-below-low + reverse, S3 day-high straddle, S2 grid).
# Injects seller_strats.js (same folder) before </body>. Idempotent: replaces its own block on re-run.
import io, os, sys
P = os.environ.get("BT_HTML") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtester.html")
JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seller_strats.js")
if not os.path.exists(P): print("backtester.html not found"); sys.exit(1)
if not os.path.exists(JS): print("seller_strats.js not found - skipped"); sys.exit(0)
h = io.open(P, encoding="utf-8").read()
js = io.open(JS, encoding="utf-8").read()
A, B = "<script>/*SELLERSTRATS*/", "/*SELLERSTRATS-END*/</script>"
block = A + "\n" + js + "\n" + B + "\n"
if A in h and B in h:
    i = h.index(A); j = h.index(B) + len(B)
    if h[j:j+1] == "\n": j += 1
    h = h[:i] + block + h[j:]
else:
    k = h.rfind("</body>")
    if k < 0: print("no </body> - skipped"); sys.exit(0)
    h = h[:k] + block + h[k:]
io.open(P, "w", encoding="utf-8").write(h)
print("seller strategies injected")
