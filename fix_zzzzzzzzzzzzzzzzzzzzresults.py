#!/usr/bin/env python3
# Results: verdicts, auto-save to server, Saved results view. Injects results.js.
# Injects results.js (same folder) before </body>. Idempotent: replaces its own block on re-run.
import io, os, sys
P = os.environ.get("BT_HTML") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtester.html")
JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.js")
if not os.path.exists(P): print("backtester.html not found"); sys.exit(1)
if not os.path.exists(JS): print("results.js not found - skipped"); sys.exit(0)
h = io.open(P, encoding="utf-8").read()
js = io.open(JS, encoding="utf-8").read()
A, B = "<script>/*RESULTSUI*/", "/*RESULTSUI-END*/</script>"
# browser only: the server engine also evaluates this page (no MutationObserver there)
block = A + "\nif (typeof MutationObserver !== 'undefined') {\n" + js + "\n}\n" + B + "\n"
if A in h and B in h:
    i = h.index(A); j = h.index(B) + len(B)
    if h[j:j+1] == "\n": j += 1
    h = h[:i] + block + h[j:]
else:
    k = h.rfind("</body>")
    if k < 0: print("no </body> - skipped"); sys.exit(0)
    h = h[:k] + block + h[k:]
io.open(P, "w", encoding="utf-8").write(h)
print("results UI injected")
