#!/usr/bin/env python3
# Saved results on the server: every backtest result the page saves is kept in /root/kite/results/
# (survives a lost laptop / browser), behind the same login as the page.
#   GET /api/results            -> list (newest first)
#   POST /api/results           -> save {meta, html, charts, params}
#   GET /api/results/<id>       -> one saved result
#   DELETE /api/results/<id>    -> delete one
# Needs server_auth.py applied first (so saved results sit behind the login).
# Self-testing (save -> list -> open -> delete, and login still enforced); auto-reverts on failure.
# Revert:  cp cloud_server.py.bak_results cloud_server.py && systemctl restart cloudserver.service
import io, sys, json, time, shutil, subprocess, py_compile, urllib.request, urllib.error
BASE = "/root/kite"; P = f"{BASE}/cloud_server.py"; SVC = "cloudserver.service"
src = io.open(P, encoding="utf-8").read()
if "# /BTAUTH" not in src: sys.exit("ABORT: run server_auth.py first (login not installed) - nothing changed")

BLOCK = r'''# BTRESULTS (server_results.py) - saved backtest results, behind the login
import os as _br_os, json as _br_js, time as _br_t, re as _br_re, http.server as _br_hs
def _br_install():
    D = "/root/kite/results"; _br_os.makedirs(D, exist_ok=True)
    _orig = _br_hs.BaseHTTPRequestHandler.parse_request
    def _send(h, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)): body = _br_js.dumps(body).encode()
        h.send_response(code); h.send_header("Content-Type", ctype); h.send_header("Content-Length", str(len(body)))
        h.send_header("Cache-Control", "no-store"); h.end_headers()
        if h.command != "HEAD": h.wfile.write(body)
        h.wfile.flush()
    def parse_request(self):
        if not _orig(self): return False
        p = self.path.split("?")[0]
        if p != "/api/results" and not p.startswith("/api/results/"): return True
        try:
            if p == "/api/results" and self.command == "GET":
                out = []
                for f in sorted(_br_os.listdir(D), reverse=True):
                    if f.endswith(".meta.json"):
                        try: out.append(_br_js.load(open(_br_os.path.join(D, f))))
                        except Exception: pass
                _send(self, 200, out)
            elif p == "/api/results" and self.command == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 15000000: _send(self, 413, {"error": "result too large"}); return False
                d = _br_js.loads(self.rfile.read(n).decode("utf-8"))
                rid = _br_t.strftime("%Y%m%d-%H%M%S") + "-" + _br_os.urandom(3).hex()
                meta = d.get("meta") or {}; meta["id"] = rid; meta["saved"] = _br_t.strftime("%Y-%m-%d %H:%M")
                d["meta"] = meta
                _br_js.dump(d, open(_br_os.path.join(D, rid + ".json"), "w"))
                _br_js.dump(meta, open(_br_os.path.join(D, rid + ".meta.json"), "w"))
                _send(self, 200, {"ok": True, "id": rid})
            else:
                rid = p[len("/api/results/"):]
                if not _br_re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}", rid): _send(self, 400, {"error": "bad id"}); return False
                f = _br_os.path.join(D, rid + ".json"); m = _br_os.path.join(D, rid + ".meta.json")
                if self.command in ("GET", "HEAD"):
                    if not _br_os.path.exists(f): _send(self, 404, {"error": "not found"}); return False
                    _send(self, 200, open(f, "rb").read())
                elif self.command == "DELETE":
                    for x in (f, m):
                        if _br_os.path.exists(x): _br_os.remove(x)
                    _send(self, 200, {"ok": True})
                else: _send(self, 405, {"error": "method not allowed"})
        except Exception as e:
            _send(self, 500, {"error": str(e)})
        return False
    _br_hs.BaseHTTPRequestHandler.parse_request = parse_request
_br_install()
# /BTRESULTS
'''
if "# BTRESULTS" in src:
    i = src.index("# BTRESULTS"); j = src.index("# /BTRESULTS") + len("# /BTRESULTS\n")
    src = src[:i] + src[j:]; print("replacing previous results block")
k = src.index("# /BTAUTH") + len("# /BTAUTH\n")
new = src[:k] + BLOCK + src[k:]

L = "http://127.0.0.1:8080"
def req(method, url, data=None):
    rq = urllib.request.Request(url, method=method, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(rq, timeout=60) as r: return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e: return e.code, ""
    except Exception as e: return "ERR %s" % e, ""
def restart():
    r = subprocess.run(["systemctl", "restart", SVC], capture_output=True, text=True)
    if r.returncode: print("WARNING: could not restart", SVC, "-", (r.stderr or r.stdout).strip())
    time.sleep(6)

shutil.copyfile(P, P + ".bak_results")
io.open(P, "w", encoding="utf-8").write(new)
try: py_compile.compile(P, doraise=True)
except Exception as e:
    shutil.copyfile(P + ".bak_results", P); sys.exit("ABORT: syntax error, reverted: %s" % e)
restart()
ok = True
s, b = req("POST", L + "/api/results", json.dumps({"meta": {"title": "self-test"}, "html": "<p>test</p>"}).encode())
rid = (json.loads(b).get("id") if s == 200 else None); print("  save ->", s, rid); ok &= bool(rid)
s, b = req("GET", L + "/api/results"); print("  list ->", s); ok &= (s == 200 and str(rid) in b)
s, b = req("GET", L + "/api/results/" + str(rid)); print("  open ->", s); ok &= (s == 200 and "self-test" in b)
s, b = req("DELETE", L + "/api/results/" + str(rid)); print("  delete ->", s); ok &= (s == 200)
s, b = req("GET", L + "/backtester.html"); print("  page (local) ->", s); ok &= (s == 200)
s, b = req("GET", "http://168.144.122.216:8080/api/results"); print("  list from outside without login (want 401) ->", s); ok &= (s == 401)
if not ok:
    shutil.copyfile(P + ".bak_results", P); restart()
    sys.exit("Check failed -> REVERTED. Send me this output.")
print("OK - saved results are ON (stored in /root/kite/results).")
print("Revert:  cp cloud_server.py.bak_results cloud_server.py && systemctl restart cloudserver.service")
