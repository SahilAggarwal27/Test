#!/usr/bin/env python3
# Speed: run the seller strategies (S2, S3, grids, walk-forward, portfolio) on the SERVER engine instead of
# downloading years of minute data into the browser. Browser keeps working as the fallback.
#  1. engine.js: adds job kind "seller" (update.sh copies the patched engine.js and restarts the engine)
#  2. page: exposes the seller renderers, and sends those runs to the engine when it is connected
import io, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
P = os.environ.get("BT_HTML", "backtester.html")
if not os.path.exists(P): print("backtester.html not found"); sys.exit(1)

# ---------- 1. engine ----------
ENGINE = r'''
// ---------- seller strategies on the server (added by fix_..srvseller.py) ----------
async function runSeller(job) {
  const p = job.params, from = p.dateFrom, to = p.dateTo, op = p.op;
  if (!from || !to || from > to) throw new Error('bad date range');
  const ctx = newContext(), SS = ctx.SellerStrats;
  if (!SS) throw new Error('seller strategies missing from page');
  const segs = segments(from, to);
  const tue = q => q.suTueOnly ? Object.assign({}, q, { dayMap: { 1: (q.dayMap && q.dayMap[1]) || 'NIFTY' }, autoExpiry: false, tradeAll: false }) : q;
  const run = { trades: [], dailyPnl: [], costs: 0, carrySkips: 0 };
  const lines = op === 'portfolio' ? (p.lines || []).map(SS.parseLine).filter(o => o && !o.error) : [];
  const pf = lines.map(() => ({}));
  const nT = (p.times || []).length, nS = (p.sls || []).length, dates = [];
  const cellDaily = (op === 'grid' || op === 'wf') ? Array.from({ length: nT }, () => Array.from({ length: nS }, () => [])) : null;
  let loadedTo = null;
  for (let i = 0; i < segs.length; i++) {
    const [S, E] = segs[i];
    const warmS = i === 0 ? S : addDays(S, -WARM);
    const lookE = addDays(E, LOOK) < to ? addDays(E, LOOK) : to;
    const prog = a => { job.progress = `segment ${i + 1}/${segs.length} · loading ${a}`; job.pct = Math.round(100 * (i + 0.5) / segs.length); };
    if (loadedTo === null || warmS > loadedTo) await loadRange(ctx, warmS, lookE, prog);
    else if (lookE > loadedTo) { const nf = addDays(loadedTo, 1); ctx.__H.trim(warmS, nf, lookE); await loadSources(ctx, nf, lookE, prog); }
    else ctx.__H.trim(warmS, warmS, lookE);
    loadedTo = lookE > (loadedTo || '') ? lookE : loadedTo;
    job.progress = `segment ${i + 1}/${segs.length} · computing ${S} → ${E}`;
    const sp = Object.assign({}, p, { dateFrom: S, dateTo: E });
    SS.resetCache();
    if (op === 'run') {
      const r = p.fn === 'S3' ? SS.runS3(tue(sp)) : SS.runS2(sp);
      run.trades.push(...r.trades); run.dailyPnl.push(...r.dailyPnl); run.costs += r.costs; run.carrySkips += r.carrySkips || 0;
    } else if (op === 'portfolio') {
      lines.forEach((o, k) => { const d = SS.runLine(o.kind === 'S3' ? Object.assign({}, sp, { maxReentries: sp.maxReentries || 1 }) : sp, o); for (const x in d) if (x >= S && x <= E) pf[k][x] = (pf[k][x] || 0) + d[x]; });
    } else if (cellDaily) {
      const dl = SS.dateList(sp);
      const cells = p.fn === 'S2' ? await SS.gridS2(sp, p.times, p.sls, null, true) : SS.gridS1(sp, p.times, p.sls, true);
      for (let a = 0; a < nT; a++) for (let b = 0; b < nS; b++) { const src = cells[a][b].daily, dst = cellDaily[a][b]; for (let k = 0; k < dl.length; k++) dst.push(src[k]); }
      dates.push(...dl);
    }
    SS.resetCache();
    job.pct = Math.round(100 * (i + 1) / segs.length);
  }
  ctx.__H.reset(null, null);
  if (op === 'run') return run;
  if (op === 'portfolio') return { list: lines.map((o, k) => ({ name: o.name, daily: pf[k] })) };
  const cells = cellDaily.map(row => row.map(arr => {
    let c = 0, pk = 0, dd = 0, days = 0, wins = 0;
    for (const v of arr) { if (v !== 0) { days++; if (v > 0) wins++; } c += v; pk = Math.max(pk, c); dd = Math.max(dd, pk - c); }
    return { net: c, dd, days, wins, trades: 0, daily: Float32Array.from(arr) };
  }));
  if (op === 'wf') return SS.walkForward(cells, dates, p.times, p.sls, p.wf || { trainM: 12, testM: 3, topN: 15 });
  return { cells: cells.map(row => row.map(c => ({ net: c.net, dd: c.dd, days: c.days, wins: c.wins, trades: 0 }))) };
}
'''
E = os.path.join(HERE, "engine.js")
if os.path.exists(E):
    e = io.open(E, encoding="utf-8").read()
    if "async function runSeller(" not in e:
        a = "async function runJob(job) {\n"
        m = "module.exports = {"
        if a in e and m in e:
            e = e.replace(a, a + "  if (job.kind === 'seller') return runSeller(job);\n", 1)
            i = e.rindex(m); e = e[:i] + ENGINE.lstrip("\n") + e[i:]
            e = e.replace("'].includes(q.kind)", "', 'seller'].includes(q.kind)", 1)
            io.open(E, "w", encoding="utf-8").write(e); print("engine.js: seller jobs added")
        else: print("engine.js anchors not found - engine unchanged")

# ---------- 2. page ----------
h = io.open(P, encoding="utf-8").read()
END = "})();\n\n/*SELLERSTRATS-END*/"
if END in h and "SellerStrats.ui =" not in h:
    h = h.replace(END, "  window.SellerStrats.ui = { renderGrid: renderGrid, renderWF: renderWF, renderPF: renderPF };\n" + END, 1)
A, B = "<script>/*SRVSELLER*/", "/*SRVSELLER-END*/</script>"
JS = r"""
(function(){
  if (typeof MutationObserver === 'undefined') return;
  const SS = window.SellerStrats; if (!SS || !SS.ui) return;
  const $ = id => document.getElementById(id), status = t => { const s = $('status'); if (s) s.textContent = t; };
  let bypass = false;
  const params = () => {
    const p = buildParams();
    p.refTime = (($('s2RefTime') || {}).value || '09:20').trim(); p.refMode = ($('s2RefMode') || {}).value || 'candle';
    p.revMode = ($('s2RevMode') || {}).value || 'reflow'; p.reSlPct = parseInt(($('s3ReSl') || {}).value || 18) / 100;
    return p;
  };
  const grid = () => {
    const step = Math.max(1, parseInt($('sweepStep').value) || 1), t0 = parseTime($('gridFrom').value || '09:16'), t1 = parseTime($('gridTo').value || '14:30');
    const times = []; for (let x = t0; x <= t1; x += step) times.push(x);
    const s0 = +$('gridSlMin').value || 15, s1 = +$('gridSlMax').value || 60, ss = Math.max(1, +$('gridSlStep').value || 1);
    const sls = []; for (let x = s0; x <= s1 + 1e-9; x += ss) sls.push(Math.round(x) / 100);
    return { times, sls };
  };
  async function viaServer(job, done) {
    try { const res = await window.__srvRun('seller', job); done(res); }
    catch (err) { console.error(err); status('Server engine failed (' + err.message + ') — running in browser…'); return false; }
    return true;
  }
  window.addEventListener('click', async e => {
    const run = e.target.closest && e.target.closest('#runBtn'), sw = e.target.closest && e.target.closest('#sweepBtn');
    if (!run && !sw) return;
    if (bypass) { bypass = false; return; }
    if (!window.__srvOK || !window.__srvRun) return;
    const st = $('strategy').value, mode = ($('sweepMode') || {}).value || '';
    let job = null, done = null;
    const p = params();
    if (!p.dateFrom || !p.dateTo) return;
    if (run && (st === 'sbl_reverse' || st === 'dayhigh_straddle')) {
      job = Object.assign({}, p, { op: 'run', fn: st === 'sbl_reverse' ? 'S2' : 'S3' });
      done = r => { render(r, p); status(`Done · ${r.dailyPnl.length} days · ${r.trades.length} trades (${job.fn}, server)`); };
    } else if (sw && mode === 'portfolio') {
      const lines = ($('pfLines').value || '').split('\n').filter(x => x.trim());
      job = Object.assign({}, p, { op: 'portfolio', lines });
      done = r => { SS.ui.renderPF(SS.overlap(r.list), p); status(`Portfolio done · ${r.list.length} strategies (server)`); };
    } else if (sw && /^(gridS|wfS)/.test(mode)) {
      const g = grid(), fn = /S2$/.test(mode) ? 'S2' : 'S1', wf = /^wf/.test(mode);
      const o = { trainM: Math.max(1, +$('wfTrain').value || 12), testM: Math.max(1, +$('wfTest').value || 3), topN: Math.max(1, +$('wfTop').value || 15) };
      job = Object.assign({}, p, { op: wf ? 'wf' : 'grid', fn, times: g.times, sls: g.sls, wf: o });
      done = r => {
        if (wf) SS.ui.renderWF(r, o, mode, p); else SS.ui.renderGrid(r.cells, g.times, g.sls, fn === 'S2' ? 'gridS2' : 'gridS1', p);
        status(`Grid done · ${g.times.length}×${g.sls.length} = ${g.times.length * g.sls.length} combos (server)`);
      };
    }
    if (!job) return;
    e.stopPropagation(); e.preventDefault();
    status('⚙️ Sending to server…');
    const ok = await viaServer(job, done);
    if (!ok) { bypass = true; (run || sw).click(); }
  }, true);
})();
"""
block = A + JS + B + "\n"
if A in h and B in h:
    i = h.index(A); j = h.index(B) + len(B)
    if h[j:j+1] == "\n": j += 1
    h = h[:i] + block + h[j:]
else:
    k = h.rfind("</body>")
    if k >= 0: h = h[:k] + block + h[k:]
io.open(P, "w", encoding="utf-8").write(h)
print("seller runs go to the server engine")
