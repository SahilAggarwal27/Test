#!/usr/bin/env python3
# /slice?from=&to=&ranks=N -> the N nearest expiries per index per day (default 1 = unchanged behaviour).
# Used by the engine's compare_exp job (Current week / Next week / Next-next week / Monthly).
# Self-testing: checks ranks=1 still matches, ranks=5 returns more expiries; auto-reverts on failure.
import io, re, sys, time, shutil, subprocess, py_compile, urllib.request, csv
BASE = "/root/kite"; P = f"{BASE}/cloud_server.py"; SVC = "cloudserver.service"
U = "http://127.0.0.1:8080/slice?from=2025-06-11&to=2025-06-11"
src = io.open(P, encoding="utf-8").read()
if "# EXPRANKS" in src:
    print("Already applied."); sys.exit(0)
a1 = "def query_slice(d_from, d_to):"
a2 = "ORDER BY expiry) = 1"
a3 = "query_slice(d_from, d_to))"
for a, n in ((a1, 1), (a2, 1)):
    if src.count(a) != n: sys.exit("ABORT: anchor %r found %d times - nothing changed" % (a, src.count(a)))
if src.count(a3) < 1: sys.exit("ABORT: slice handler call not found - nothing changed")
new = (src.replace(a1, "def query_slice(d_from, d_to, ranks=1):\n    ranks = max(1, min(6, int(ranks or 1)))")
          .replace(a2, "ORDER BY expiry) <= {ranks}")
          .replace(a3, "query_slice(d_from, d_to, (q.get('ranks', ['1'])[0] or '1')))")
          .rstrip("\n") + "\n# EXPRANKS\n")

def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=600) as r: body = r.read().decode("utf-8", "ignore")
        rows = list(csv.DictReader(io.StringIO(body)))
        return len(rows), sorted({(x["instrument"], x["expiry"]) for x in rows})
    except Exception as e:
        return None, str(e)
def restart():
    r = subprocess.run(["systemctl", "restart", SVC], capture_output=True, text=True)
    if r.returncode: print("WARNING: could not restart", SVC, "-", (r.stderr or r.stdout).strip())
    time.sleep(6)

n0, e0 = fetch(U); print("BEFORE ranks=1:", n0, "rows", e0)
shutil.copyfile(P, P + ".bak_exp")
io.open(P, "w", encoding="utf-8").write(new)
try:
    py_compile.compile(P, doraise=True)
except Exception as e:
    shutil.copyfile(P + ".bak_exp", P); sys.exit("ABORT: syntax error, reverted: %s" % e)
restart()
n1, e1 = fetch(U); n5, e5 = fetch(U + "&ranks=5")
print("AFTER  ranks=1:", n1, "rows", e1)
print("AFTER  ranks=5:", n5, "rows", e5)
if n1 is None or n5 is None or n1 != n0 or not isinstance(e5, list) or len(e5) <= len(e1):
    shutil.copyfile(P + ".bak_exp", P); restart()
    sys.exit("Check failed -> REVERTED. Send me this output.")
print("OK - /slice now accepts ranks=N. Revert:  cp cloud_server.py.bak_exp cloud_server.py && systemctl restart cloudserver.service")
