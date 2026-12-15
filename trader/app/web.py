import secrets

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .settings import env, today

security = HTTPBasic()


def auth(c: HTTPBasicCredentials = Depends(security)):
    ok = secrets.compare_digest(c.username, env("DASH_USER", "")) and \
        secrets.compare_digest(c.password, env("DASH_PASS", ""))
    if not ok or not env("DASH_PASS"):
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})


def create_app(engine):
    app = FastAPI(title="D.R. Quant Trader")
    e = engine

    @app.on_event("startup")
    def _start():
        e.start()

    # login: Zerodha redirect URL must be <public_url>/callback
    @app.get("/login")
    def login():
        if e.cfg.get("token_file"):
            return HTMLResponse("<h2>Login is handled by the data collector - nothing to do here.</h2>")
        return RedirectResponse(e.kite_login_url())

    @app.get("/callback", response_class=HTMLResponse)
    def callback(request_token: str = "", status: str = ""):
        if status != "success" or not request_token:
            return "<h2>Login failed</h2>"
        try:
            e.complete_login(request_token)
        except Exception as ex:
            return f"<h2>Login error: {ex}</h2>"
        return "<h2 style='font-family:sans-serif'>✅ Logged in. Auto-trading is live for today. You can close this.</h2>"

    @app.get("/api/state", dependencies=[Depends(auth)])
    def state():
        r = u = 0.0
        if e.ready():
            try:
                r, u = e.day_pnl()
            except Exception:
                pass
        return {
            "mode": e.cfg["mode"], "logged_in": e.ready(), "shared": bool(e.cfg.get("token_file")), "halted": e.halted(), "today": str(today()),
            "realised": round(r), "unrealised": round(u),
            "strategies": [{"name": s.name, "enabled": e.enabled(s.name), "entry": s.entry_time,
                            "cfg": {k: v for k, v in s.cfg.items() if k not in ("name",)}} for s in e.strategies],
            "positions": e.db.positions(),
            "events": e.db.q("SELECT * FROM events ORDER BY id DESC LIMIT 60"),
        }

    @app.post("/api/toggle/{name}", dependencies=[Depends(auth)])
    def toggle(name: str):
        e.db.set(f"enabled:{name}", 0 if e.enabled(name) else 1)
        e.event("INFO", f"strategy {name} {'ENABLED' if e.enabled(name) else 'DISABLED'}")
        return {"ok": True}

    @app.post("/api/kill", dependencies=[Depends(auth)])
    def kill():
        e.halt("KILL SWITCH pressed - squaring off everything, halted today")
        return {"ok": True}

    @app.post("/api/resume", dependencies=[Depends(auth)])
    def resume():
        e.resume()
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(auth)])
    def home():
        return PAGE

    return app


PAGE = """<!doctype html><html><head><meta name=viewport content="width=device-width,initial-scale=1">
<title>D.R. Quant Trader</title><style>
body{font-family:system-ui,sans-serif;margin:16px;background:#0f1115;color:#e6e6e6}
h1{font-size:20px;margin:0 0 12px}.row{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}
.card{background:#181b22;border:1px solid #2a2f3a;border-radius:10px;padding:10px 14px}
.b{font-size:18px;font-weight:600}.g{color:#4ade80}.r{color:#f87171}.y{color:#facc15}
table{width:100%;border-collapse:collapse;font-size:13px}td,th{padding:6px;border-bottom:1px solid #2a2f3a;text-align:left}
button{background:#2a2f3a;color:#fff;border:0;border-radius:8px;padding:8px 12px;cursor:pointer}
.kill{background:#b91c1c}.on{background:#15803d}a{color:#60a5fa}</style></head><body>
<h1>D.R. Quant Trader</h1>
<div class=row id=topbar></div>
<div class=card><b>Strategies</b><table id=st></table></div><br>
<div class=card><b>Positions</b><table id=pos></table></div><br>
<div class=card><b>Log</b><table id=ev></table></div>
<script>
const f=(u,o)=>fetch(u,o).then(r=>r.json());
const post=u=>f(u,{method:'POST'}).then(load);
function cls(v){return v>=0?'g':'r'}
async function load(){const s=await f('/api/state');
document.getElementById("topbar").innerHTML=`<div class=card>Mode<div class="b ${s.mode=='live'?'r':'y'}">${s.mode.toUpperCase()}</div></div>
<div class=card>Kite<div class="b ${s.logged_in?'g':'r'}">${s.logged_in?'Logged in':(s.shared?'Waiting for collector':'<a href=/login>Login</a>')}</div></div>
<div class=card>Realised<div class="b ${cls(s.realised)}">₹${s.realised.toLocaleString('en-IN')}</div></div>
<div class=card>Open MTM<div class="b ${cls(s.unrealised)}">₹${s.unrealised.toLocaleString('en-IN')}</div></div>
<div class=card>${s.halted?'<div class="b r">HALTED</div><button onclick="post(\\'/api/resume\\')">Resume</button>':
'<button class=kill onclick="confirm(\\'Square off ALL and halt?\\')&&post(\\'/api/kill\\')">KILL SWITCH</button>'}</div>`;
st.innerHTML='<tr><th>Strategy</th><th>Entry</th><th>Lots</th><th>Indices</th><th></th></tr>'+s.strategies.map(x=>
`<tr><td>${x.name}</td><td>${x.entry}</td><td>${x.cfg.lots}</td><td>${(x.cfg.indices||[]).join('/')}</td>
<td><button class="${x.enabled?'on':''}" onclick="post('/api/toggle/${x.name}')">${x.enabled?'ON':'OFF'}</button></td></tr>`).join('');
pos.innerHTML='<tr><th>Date</th><th>Strategy</th><th>Symbol</th><th>Qty</th><th>Trig</th><th>SL</th><th>Sold</th><th>Bought</th><th>Status</th><th>P&L</th></tr>'+
s.positions.map(p=>{const pl=(p.entry_price!=null&&p.exit_price!=null)?Math.round((p.entry_price-p.exit_price)*p.qty):'';
return `<tr><td>${p.opened_on}</td><td>${p.strategy}</td><td>${p.symbol}</td><td>${p.qty}</td><td>${p.entry_trigger}</td>
<td>${p.sl_trigger}</td><td>${p.entry_price??''}</td><td>${p.exit_price??''}</td><td>${p.status}${p.exit_reason?' · '+p.exit_reason:''}</td>
<td class="${pl===''?'':cls(pl)}">${pl}</td></tr>`}).join('');
ev.innerHTML=s.events.map(x=>`<tr><td>${x.ts}</td><td class="${x.level=='ERROR'?'r':x.level=='WARN'?'y':''}">${x.msg}</td></tr>`).join('');}
load();setInterval(load,5000);
</script></body></html>"""
