#!/usr/bin/env python3
# Range Breakout: "Compare expiries" scenario -> Current week (W1) vs Next week (W2) vs Next-next week (W3) vs Monthly,
# same live rules (carry in, flat at 3:00 PM on the index's weekly expiry day). Runs on the server engine (kind compare_exp),
# which asks /slice for the 5 nearest expiries. Also: expiry types w2 / w3, non-nearest expiries are picked from ALL strikes
# of the day (skip the day if that expiry has no data, never mix contracts), and every RB trade records its expiry.
import io, os, sys, shutil
P = os.environ.get("BT_HTML", "backtester.html")
s = io.open(P, encoding="utf-8").read()
# ---- engine.js (copied to the engine by update.sh after the fix scripts run, from this same folder) ----
def patch_engine():
    ep = os.path.join(os.path.dirname(os.path.abspath(P)), "engine.js")
    if not os.path.exists(ep): print("engine.js not found - skipped"); return
    e = io.open(ep, encoding="utf-8").read()
    if "compare_exp" in e: print("engine.js already has compare_exp"); return
    R = [
     ("const VERSION = 'engine-2-vix';", "const VERSION = 'engine-3-exp';"),
     ("    ctx.__H.ingest(parseCsv(await getText(`${SLICE}?from=${a}&to=${b}`)));",
      "    ctx.__H.ingest(parseCsv(await getText(`${SLICE}?from=${a}&to=${b}` + (ctx.__ranks ? `&ranks=${ctx.__ranks}` : ''))));"),
     ("  const VXV = kind === 'compare_vix' ? vixVariants(p) : null;",
      "  const VXV = kind === 'compare_vix' ? vixVariants(p) : null;\n"
      "  // compare_exp: same live Range Breakout rules on 4 contracts -> Current week / Next week / Next-next week / Monthly\n"
      "  const EXV = kind === 'compare_exp' ? { w1: 'nearest', w2: 'w2', w3: 'w3', monthly: 'monthly' } : null;\n"
      "  const exs = {}; if (EXV) { ctx.__ranks = 5; for (const k in EXV) exs[k] = { trades: [], daily: [], costs: 0, carrySkips: 0 }; }"),
     ("    if (kind === 'compare_vix') {\n      for (const k in VXV)",
      "    if (kind === 'compare_exp') {\n"
      "      for (const k in EXV) { const r = ctx.__H.day(Object.assign({}, p, { strategy: 'breakdown', rbExpMode: 'flat1500', expFlatIdx: true, expiryType: EXV[k] }), S, E), c = exs[k];\n"
      "        c.trades.push(...r.trades); c.daily.push(...r.daily); c.costs += r.costs; c.carrySkips += r.carrySkips; }\n"
      "    } else if (kind === 'compare_vix') {\n      for (const k in VXV)"),
     ("    } else if (kind !== 'cross_expiry' && kind !== 'compare_vix') {",
      "    } else if (kind !== 'cross_expiry' && kind !== 'compare_vix' && kind !== 'compare_exp') {"),
     ("  if (kind === 'compare_ce') { const ce3",
      "  if (kind === 'compare_exp') { const ex = {}; for (const k in exs) ex[k] = { trades: exs[k].trades, dailyPnl: exs[k].daily, costs: exs[k].costs, carrySkips: exs[k].carrySkips }; return { ex }; }\n"
      "  if (kind === 'compare_ce') { const ce3"),
     ("'compare_ce', 'compare_vix'].includes(q.kind)", "'compare_ce', 'compare_vix', 'compare_exp'].includes(q.kind)"),
     # far_expiry/YYYY-MM.csv (kite_far_collect.py, from 15-Dec-2026): labelled W1/W2/W3/Monthly minutes, read only for compare_exp
     ("  if (ov(live)) ctx.__H.ingest(parseCsv(fs.readFileSync(live, 'utf8')));\n}",
      "  if (ov(live)) ctx.__H.ingest(parseCsv(fs.readFileSync(live, 'utf8')));\n"
      "  const fd = path.join(BASE, 'far_expiry');\n"
      "  if (ctx.__ranks && fs.existsSync(fd)) for (const fn of fs.readdirSync(fd).sort()) {\n"
      "    const m = fn.match(/^(\\d{4}-\\d{2})\\.csv$/); if (!m || m[1] < from.slice(0, 7) || m[1] > to.slice(0, 7)) continue;\n"
      "    const rows = parseCsv(fs.readFileSync(path.join(fd, fn), 'utf8')).filter(r => { const d = String(r.datetime || '').slice(0, 10); return d >= from && d <= to; });\n"
      "    ctx.__H.ingestFar(rows); ctx.__H.dropUnlabeled(rows);\n"
      "  }\n}"),
     ("  setOhlc(v){ OHLC_MODE = v; },",
      "  setOhlc(v){ OHLC_MODE = v; },\n"
      "  ingestFar(rows){ for (const r of rows) {   // labelled contracts, bypassing the OHLC de-dup (which ignores expiry)\n"
      "    if (!r || !r.datetime || !r.instrument || !r.expiry) continue; const sp = String(r.datetime).split(' '), date = sp[0], time = String(sp[1] || '').slice(0, 5); if (!time) continue;\n"
      "    if (RANGE_FROM && (date < RANGE_FROM || date > RANGE_TO)) continue; const exp = String(r.expiry).slice(0, 10), key = r.instrument + '|' + date + ' ' + time + '|' + r.strike + '|' + exp;\n"
      "    if (SEEN.has(key)) continue; SEEN.add(key); const gd = GROUPED[date] = GROUPED[date] || {}, gi = gd[r.instrument] = gd[r.instrument] || {};\n"
      "    (gi[r.strike] = gi[r.strike] || []).push({ time, ce: r.ce_ltp, pe: r.pe_ltp, ce_h: r.ce_h, ce_l: r.ce_l, pe_h: r.pe_h, pe_l: r.pe_l, spot: r.spot, exp }); } },\n"
      "  dropUnlabeled(rows){ const ds = new Set(rows.map(r => String(r.datetime || '').slice(0, 10)));   // where labelled contracts exist, drop the unlabelled live copy\n"
      "    for (const d of ds) { const g = GROUPED[d]; if (!g) continue; for (const i in g) for (const k in g[i]) { const a = g[i][k]; if (a.some(x => x.exp)) g[i][k] = a.filter(x => x.exp); } } },"),
    ]
    for a, b in R:
        if e.count(a) != 1: print("ABORT engine.js: anchor count %d: %s" % (e.count(a), a[:70])); sys.exit(1)
        e = e.replace(a, b)
    io.open(ep, "w", encoding="utf-8").write(e)
    print("engine.js: compare_exp added")
patch_engine()

if "/*EXPCMP*/" in s:
    print("Already fixed."); sys.exit(0)
def rep(a, b):
    global s
    if s.count(a) != 1:
        print("ABORT: anchor count %d != 1: %s" % (s.count(a), a[:80])); sys.exit(1)
    s = s.replace(a, b)

# 1) expiry types W2 / W3
rep("  if (type === 'next') return list[1] || list[0];",
    "  if (type === 'next') return list[1] || list[0];\n"
    "  if (type === 'w2') return list[1] || null;   /*EXPCMP*/\n"
    "  if (type === 'w3') return list[2] || null;")

# 2) non-nearest expiry: choose from every strike's expiries that day; skip the day if missing
rep("    let tgt = exps.length ? pickExpiry(exps, date, params.expiryType || 'nearest') : null;\n",
    "    let tgt = exps.length ? pickExpiry(exps, date, params.expiryType || 'nearest') : null;\n"
    "    if (params.expiryType && params.expiryType !== 'nearest') {\n"
    "      const allE = new Set(); for (const s0 in GROUPED[date][inst]) for (const r0 of GROUPED[date][inst][s0]) if (r0.exp) allE.add(r0.exp);\n"
    "      tgt = allE.size ? pickExpiry([...allE].sort(), date, params.expiryType) : null;\n"
    "      if (!tgt) continue;\n"
    "      if (params.expiryType === 'monthly' && typeof ceExpDow === 'function') {   // must really be the month's last expiry, not just the only one in the data\n"
    "        const wd = ceExpDow(inst, tgt), t0 = new Date(tgt + 'T00:00:00Z'), last = new Date(Date.UTC(t0.getUTCFullYear(), t0.getUTCMonth() + 1, 0));\n"
    "        if (wd != null) { while (last.getUTCDay() !== wd) last.setUTCDate(last.getUTCDate() - 1); if (Math.abs(last - t0) / 86400000 > 2) continue; }\n"
    "      }\n"
    "    }\n")

# 3) live rule for further expiries: on the index's weekly expiry day the position does NOT carry (flat at 3 PM)
rep("        for (let j = di + 1; j < dates.length && j <= di + 6; j++) {\n"
    "          const nd = dates[j];\n"
    "          const same = mseries(nd).filter(r => parseTime(r.time) <= rbCut(nd))",
    "        const noCarry = !!params.expFlatIdx && rbx === 'flat1500' && typeof ceCalendarExp === 'function' && ceCalendarExp(date, inst) === date;\n"
    "        for (let j = di + 1; !noCarry && j < dates.length && j <= di + 6; j++) {\n"
    "          const nd = dates[j];\n"
    "          const same = mseries(nd).filter(r => parseTime(r.time) <= rbCut(nd))")

# 4) RB trades carry their expiry
rep("      ceTrades.forEach(t => dayTrades.push({...t, date, instrument:inst, leg:'CE', strike:atm}));\n"
    "      peTrades.forEach(t => dayTrades.push({...t, date, instrument:inst, leg:'PE', strike:atm}));",
    "      ceTrades.forEach(t => dayTrades.push({...t, date, instrument:inst, leg:'CE', strike:atm, expiry:tgt}));\n"
    "      peTrades.forEach(t => dayTrades.push({...t, date, instrument:inst, leg:'PE', strike:atm, expiry:tgt}));")

# 6) further expiries are thinly traded: drop minutes with a 0 / missing premium on either leg, and fix 0 lows
rep("spot: r.spot, exp: r.exp }));\n    };\n    let series = mseries(date);",
    "spot: r.spot, exp: r.exp }))\n"
    "        .filter(x => !(params.expiryType && params.expiryType !== 'nearest') || (x.ce > 0 && x.pe > 0))\n"
    "        .map(x => (params.expiryType && params.expiryType !== 'nearest') ? Object.assign(x, { ce_l: (x.ce_l > 0 ? x.ce_l : x.ce), pe_l: (x.pe_l > 0 ? x.pe_l : x.pe), ce_h: (x.ce_h > 0 ? x.ce_h : x.ce), pe_h: (x.pe_h > 0 ? x.pe_h : x.pe) }) : x);\n"
    "    };\n    let series = mseries(date);")

# 5) Scenario entry
rep("['rb:sq14','Exit at 2:00 PM'], ['rb:compare','\\u2696\\ufe0f Compare: 3:25 PM vs 2:00 PM']],",
    "['rb:sq14','Exit at 2:00 PM'], ['rb:compare','\\u2696\\ufe0f Compare: 3:25 PM vs 2:00 PM'],"
    " ['rb:expcmp','\\u2696\\ufe0f Compare expiries: Current week vs Next week vs Next-next week vs Monthly']],")
rep("    window.__cmpKind = (mode === 'compare') ? (k === 'ce' ? 'compare_ce' : 'compare_rb') : null;\n"
    "    if (k === 'rb' && mode !== 'compare') {",
    "    window.__cmpKind = (mode === 'compare') ? (k === 'ce' ? 'compare_ce' : 'compare_rb') : (mode === 'expcmp' ? 'compare_exp' : null);\n"
    "    if (k === 'rb' && mode !== 'compare' && mode !== 'expcmp') {")

JS = r"""
<script>
/*EXPCMP*/
(function(){
  const EXV = [['w1','Current Week'], ['w2','Next Week'], ['w3','Next-next Week'], ['monthly','Monthly']];
  const _rca = window.runCompareAll;
  window.runCompareAll = function(){ if (window.__cmpKind === 'compare_exp') return runExpCompare(); return _rca.apply(this, arguments); };
  async function runExpCompare(){
    const base = Object.assign(buildParams(), { strategy: 'breakdown', rbExpMode: 'flat1500', expFlatIdx: true });
    if (!base.dateFrom || !base.dateTo) { $('status').textContent = 'Pick From and To dates first.'; return; }
    if (!window.__srvOK || !window.__srvRun) { $('status').textContent = 'Expiry compare runs on the server engine (port 8090) — it is not reachable right now.'; return; }
    try {
      const res = await window.__srvRun('compare_exp', base);
      if (!res || !res.ex) throw new Error('engine not updated yet (wait 2 min for auto-deploy)');
      renderExp(res, base);
      $('status').textContent = 'Expiry compare done on server · ' + fmtD(base.dateFrom) + ' → ' + fmtD(base.dateTo);
    } catch (e) { console.error(e); $('status').textContent = 'Server: ' + e.message; }
  }
  const dd = e => e ? new Date(e + 'T00:00:00').toLocaleDateString('en-GB', { day: '2-digit', month: 'short' }) : '';
  function renderExp(res, base){
    const cap = base.capital || 200000;
    const cost = t => { const lq = SPECS[t.instrument] ? SPECS[t.instrument].lot : 0; return base.brokerage * base.lots + base.slippage * lq * base.lots; };
    const S = {};
    for (const [k] of EXV) {
      const r = res.ex[k]; if (!r) continue;
      const tr = r.trades || [];
      const byD = {}, expD = {};
      for (const x of (r.dailyPnl || [])) byD[x.date] = (byD[x.date] || 0) + x.pnl;
      for (const t of tr) if (t.expiry) (expD[t.date] = expD[t.date] || new Set()).add(t.expiry);
      const ds = Object.keys(byD).sort(); let cum = 0, pk = 0, mdd = 0; const curve = {};
      for (const d of ds) { cum += byD[d]; pk = Math.max(pk, cum); mdd = Math.min(mdd, cum - pk); curve[d] = cum; }
      const v = ds.map(d => byD[d]);
      const pts = tr.reduce((a, t) => a + (t.pts != null ? t.pts : (t.ep != null && t.xp != null ? t.ep - t.xp : 0)), 0);
      const gaps = tr.filter(t => t.expiry).map(t => (new Date(t.expiry) - new Date(t.date)) / 86400000);
      const c = tr.reduce((a, t) => a + cost(t), 0);
      S[k] = { net: cum - c, gross: cum, costs: c, pts, mdd, days: ds.length, trades: tr.length,
               sl: tr.filter(t => String(t.reason).endsWith('SL')).length,
               winPct: ds.length ? v.filter(x => x > 0).length / ds.length * 100 : 0,
               best: v.length ? Math.max(...v) : 0, worst: v.length ? Math.min(...v) : 0,
               gap: gaps.length ? gaps.reduce((a, b) => a + b, 0) / gaps.length : null, byD, expD, curve };
    }
    const have = EXV.filter(([k]) => S[k]);
    if (!have.length) { $('main').innerHTML = '<div class="empty"><h2>No results</h2><p>No data for these dates.</p></div>'; return; }
    const money = x => fmt(x) + ' <span style="font-size:11px;opacity:.6">(' + (x / cap * 100).toFixed(1) + '%)</span>';
    const row = (label, f, get, hb = true) => { const vals = have.map(([k]) => get(S[k])); const best = hb ? Math.max(...vals) : Math.min(...vals);
      return '<tr><td>' + label + '</td>' + vals.map(x => '<td class="right ' + (x > 0 && f !== String ? '' : '') + '"' + (x === best ? ' style="background:#eaf8ee;font-weight:700"' : '') + '>' + f(x) + '</td>').join('') + '</tr>'; };
    const head = have.map(([k, n]) => '<th class="right">' + n + (S[k].gap != null ? '<div style="font-weight:400;font-size:11px;opacity:.7">avg ' + S[k].gap.toFixed(1) + ' days to expiry</div>' : '') + '</th>').join('');
    const ranked = have.slice().sort((a, b) => S[b[0]].net - S[a[0]].net);
    const dates = [...new Set(have.flatMap(([k]) => Object.keys(S[k].byD)))].sort();
    const rows = dates.map(d => '<tr><td>' + fmtD(d) + '</td><td>' + ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][(new Date(d).getDay() + 6) % 7] + '</td>' +
      have.map(([k]) => { const z = S[k].byD[d]; if (z == null) return '<td class="right" style="color:#bbb">—</td>';
        const ex = S[k].expD[d] ? [...S[k].expD[d]].map(dd).join(', ') : '';
        return '<td class="right ' + (z > 0 ? 'green' : z < 0 ? 'red' : '') + '">' + fmt(z) + (ex ? ' <span style="font-size:11px;color:#6c7a89">(' + ex + ')</span>' : '') + '</td>'; }).join('') + '</tr>').join('');
    const P = x => (x >= 0 ? '+' : '') + Math.round(x).toLocaleString('en-IN');
    $('main').innerHTML = `
      <div class="card pos" style="margin:6px 0 16px;text-align:left;padding:16px 18px">
        <div class="t">Results — Range Breakout as traded live, by expiry (${fmtD(base.dateFrom)} → ${fmtD(base.dateTo)})</div>
        <div class="v">${ranked[0][1]}</div>
        <div class="sub2">${ranked.map(([k, n], i) => (i + 1) + '. ' + n + ' ' + fmt(S[k].net)).join(' &nbsp;·&nbsp; ')}</div>
      </div>
      <div style="overflow-x:auto"><table style="max-width:1100px"><thead><tr><th>Metric</th>${head}</tr></thead><tbody>
        ${row('Profit after costs', money, x => x.net)}
        ${row('Points (sell − buy)', P, x => x.pts)}
        ${row('Biggest fall from a peak', money, x => x.mdd)}
        ${row('Winning days %', x => x.toFixed(1) + '%', x => x.winPct)}
        ${row('Best day', fmt, x => x.best)}${row('Worst day', fmt, x => x.worst)}
        ${row('Trading days', String, x => x.days)}
        ${row('Number of trades', String, x => x.trades, false)}${row('Stop-loss hits', String, x => x.sl, false)}
        ${row('Brokerage + slippage', fmt, x => x.costs, false)}
      </tbody></table></div>
      <div style="font-size:12px;color:#6c7a89;margin-top:6px">Same rules in every column: reference window ${base.refStart}–${base.refEnd}, sell below Low, SL = High, carried overnight, everything flat at 3:00 PM on the index's weekly expiry day. Only the contract differs. A day is skipped (not mixed) when that expiry has no data — compare "Trading days". Expiry traded is shown next to each day's P&amp;L.</div>
      <div class="chart-wrap" style="margin-top:16px"><canvas id="expChart"></canvas></div>
      <h3 style="margin-top:8px">Day by day</h3>
      <div style="max-height:460px;overflow:auto;border:1px solid #e5e7eb;border-radius:6px">
      <table><thead><tr><th>Date</th><th>Day</th>${have.map(([, n]) => '<th class="right">' + n + '</th>').join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
    const COLS = ['#1F3864', '#e67e22', '#16a085', '#8e44ad'];
    const dsets = have.map(([k, n], i) => { let l = 0; return { label: n, data: dates.map(d => (S[k].curve[d] != null ? (l = S[k].curve[d]) : l)),
      borderColor: COLS[i % 4], backgroundColor: 'transparent', tension: 0.1, pointRadius: 1 }; });
    if (window._expChart) window._expChart.destroy();
    window._expChart = new Chart($('expChart').getContext('2d'), { type: 'line', data: { labels: dates.map(fmtD), datasets: dsets },
      options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { title: { display: true, text: 'Total profit over time (before costs)' } } } });
    window._lastExp = { res, base };
  }
})();
</script>
"""
idx = s.rfind("</body>")
if idx < 0:
    print("ABORT: </body> not found"); sys.exit(1)
s = s[:idx] + JS + s[idx:]
shutil.copyfile(P, P + ".bakexpcmp")
io.open(P, "w", encoding="utf-8").write(s)
print("Expiry compare (W1 / W2 / W3 / Monthly) added.")
