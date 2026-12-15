#!/usr/bin/env python3
# Simple UI: presets, "What do you want to do?", plain names + explanations, Advanced box. Injects simple_ui.js.
# Injects simple_ui.js (same folder) before </body>. Idempotent: replaces its own block on re-run.
import io, os, sys
P = os.environ.get("BT_HTML") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtester.html")
JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "simple_ui.js")
if not os.path.exists(P): print("backtester.html not found"); sys.exit(1)
if not os.path.exists(JS): print("simple_ui.js not found - skipped"); sys.exit(0)
h = io.open(P, encoding="utf-8").read()
js = io.open(JS, encoding="utf-8").read()
A, B = "<script>/*SIMPLEUI*/", "/*SIMPLEUI-END*/</script>"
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
print("simple UI injected")
