#!/usr/bin/env python3
# Login support: the page talks to the engine through /eng on the same address (behind the login),
# server URLs follow whatever address the page was opened from (IP or Cloudflare link),
# and the engine (port 8090) listens only inside the server (update.sh copies this patched engine.js).
import io, os, re, sys
P = os.environ.get("BT_HTML", "backtester.html")
if not os.path.exists(P): print("backtester.html not found"); sys.exit(1)
s = io.open(P, encoding="utf-8").read(); n0 = s
s = s.replace("const ENG = 'http://' + location.hostname + ':8090';", "const ENG = location.origin + '/eng';")
s = re.sub(r"'http://168\.144\.122\.216:8080/([^']*)'", r"(location.origin + '/\1')", s)
if s != n0: io.open(P, "w", encoding="utf-8").write(s); print("engine via /eng, same-origin server URLs")
E = os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine.js")
if os.path.exists(E):
    e = io.open(E, encoding="utf-8").read()
    a = "srv.listen(PORT, '0.0.0.0',"
    if a in e:
        io.open(E, "w", encoding="utf-8").write(e.replace(a, "srv.listen(PORT, process.env.ENGINE_HOST || '127.0.0.1',"))
        print("engine.js: listens on 127.0.0.1 only")
