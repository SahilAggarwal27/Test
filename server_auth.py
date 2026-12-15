#!/usr/bin/env python3
# Password-protect the backtester server (port 8080) with a browser login (HTTP Basic auth).
#   usage:  python3 server_auth.py <username> <salt_hex> <pbkdf2_sha256_hex>
# Only a salted PBKDF2 hash is stored (/root/kite/.bt_auth.json, chmod 600) - never the password.
# Also adds /eng/... on port 8080 as a same-origin proxy to the engine (127.0.0.1:8090), so the engine
# can be closed to the internet and sits behind the same login.
# Requests from the server itself (127.0.0.1: engine, cron scripts) skip the login.
# Self-testing: checks no-login -> 401, wrong login -> 401, right login -> 200, local -> 200; auto-reverts on failure.
# Revert:  cp cloud_server.py.bak_auth cloud_server.py && systemctl restart cloudserver.service
import io, os, sys, json, time, shutil, base64, subprocess, py_compile, urllib.request, urllib.error
BASE = "/root/kite"; P = f"{BASE}/cloud_server.py"; SVC = "cloudserver.service"; AUTH = f"{BASE}/.bt_auth.json"
ITERS = 200000
if len(sys.argv) != 4: sys.exit("usage: python3 server_auth.py <username> <salt_hex> <hash_hex>")
user, salt, hsh = sys.argv[1], sys.argv[2], sys.argv[3]
src = io.open(P, encoding="utf-8").read()
if "BaseHTTPRequestHandler" not in src and "SimpleHTTPRequestHandler" not in src and "http.server" not in src:
    sys.exit("ABORT: cloud_server.py is not an http.server app - nothing changed. Send me this output.")

io.open(AUTH, "w").write(json.dumps({"user": user, "salt": salt, "hash": hsh, "iters": ITERS}))
os.chmod(AUTH, 0o600)
print("login saved (hash only) ->", AUTH)

BLOCK = r'''
# BTAUTH (server_auth.py) - browser login for every request except from the server itself; /eng/* -> engine
import http.server as _bt_hs, http.client as _bt_hc, base64 as _bt_b64, hashlib as _bt_hl, hmac as _bt_hm, json as _bt_js
def _bt_install():
    try: _cfg = _bt_js.load(open("/root/kite/.bt_auth.json"))
    except Exception: _cfg = None
    _ok = set(); _LOCAL = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
    _orig = _bt_hs.BaseHTTPRequestHandler.parse_request
    def _check(h):
        if not _cfg: return True
        a = h.headers.get("Authorization", "")
        if a in _ok: return True
        if not a.startswith("Basic "): return False
        try: u, _, p = _bt_b64.b64decode(a[6:]).decode("utf-8").partition(":")
        except Exception: return False
        d = _bt_hl.pbkdf2_hmac("sha256", p.encode(), bytes.fromhex(_cfg["salt"]), int(_cfg["iters"])).hex()
        good = _bt_hm.compare_digest(u, _cfg["user"]) and _bt_hm.compare_digest(d, _cfg["hash"])
        if good: _ok.add(a)
        return good
    def _proxy(h):
        n = int(h.headers.get("Content-Length") or 0); body = h.rfile.read(n) if n else None
        try:
            c = _bt_hc.HTTPConnection("127.0.0.1", 8090, timeout=900)
            hd = {"Content-Type": h.headers.get("Content-Type", "application/json")}
            c.request(h.command, h.path[4:] or "/", body=body, headers=hd); r = c.getresponse(); data = r.read()
            h.send_response(r.status); h.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
        except Exception as e:
            data = _bt_js.dumps({"ok": False, "error": "engine unreachable: %s" % e}).encode()
            h.send_response(502); h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(data))); h.send_header("Cache-Control", "no-store"); h.end_headers()
        if h.command != "HEAD": h.wfile.write(data)
        h.wfile.flush()
    def parse_request(self):
        if not _orig(self): return False
        if self.client_address[0] not in _LOCAL and not _check(self):
            self.send_response(401); self.send_header("WWW-Authenticate", 'Basic realm="DRB Backtester", charset="UTF-8"')
            self.send_header("Content-Length", "0"); self.end_headers(); self.wfile.flush(); self.close_connection = True
            return False
        if self.path == "/eng" or self.path.startswith("/eng/"):
            _proxy(self); return False
        return True
    _bt_hs.BaseHTTPRequestHandler.parse_request = parse_request
_bt_install()
# /BTAUTH
'''
if "# BTAUTH" in src:
    i = src.index("\n# BTAUTH"); j = src.index("# /BTAUTH") + len("# /BTAUTH\n")
    src = src[:i] + src[j:]
    print("replacing previous login block")
lines = src.split("\n"); k = 0
while k < len(lines) and (lines[k].startswith("#!") or lines[k].startswith("# -*-")): k += 1
new = "\n".join(lines[:k]) + ("\n" if k else "") + BLOCK.lstrip("\n") + "\n".join(lines[k:])

PUB = "http://168.144.122.216:8080"
def get(url, auth=None):
    rq = urllib.request.Request(url, method="GET")
    if auth: rq.add_header("Authorization", "Basic " + base64.b64encode(auth.encode()).decode())
    try:
        with urllib.request.urlopen(rq, timeout=60) as r: r.read(200); return r.status
    except urllib.error.HTTPError as e: return e.code
    except Exception as e: return "ERR %s" % e
def restart():
    r = subprocess.run(["systemctl", "restart", SVC], capture_output=True, text=True)
    if r.returncode: print("WARNING: could not restart", SVC, "-", (r.stderr or r.stdout).strip())
    time.sleep(6)

shutil.copyfile(P, P + ".bak_auth")
io.open(P, "w", encoding="utf-8").write(new)
try:
    py_compile.compile(P, doraise=True)
except Exception as e:
    shutil.copyfile(P + ".bak_auth", P); sys.exit("ABORT: syntax error, reverted: %s" % e)
restart()
pw_check = os.environ.get("BT_TEST_PW")          # optional: test the real password too (not stored anywhere)
res = {
  "public, no login (want 401)": get(PUB + "/backtester.html"),
  "public, wrong login (want 401)": get(PUB + "/backtester.html", user + ":wrong-password"),
  "local, no login (want 200)": get("http://127.0.0.1:8080/backtester.html"),
}
if pw_check: res["public, right login (want 200)"] = get(PUB + "/backtester.html", user + ":" + pw_check)
for k2, v in res.items(): print(" ", k2, "->", v)
want = {k2: (401 if "want 401" in k2 else 200) for k2 in res}
if any(res[k2] != want[k2] for k2 in res):
    shutil.copyfile(P + ".bak_auth", P); restart()
    sys.exit("Check failed -> REVERTED (site open as before). Send me this output.")
print("OK - login is ON. Open http://168.144.122.216:8080/backtester.html and sign in.")
print("Revert:  cp cloud_server.py.bak_auth cloud_server.py && systemctl restart cloudserver.service")
