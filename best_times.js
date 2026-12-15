#!/usr/bin/env node
// Best timings, saved daily. For every trading day it stores the P&L of:
//   S1 Timed straddle: every entry minute 09:16-14:30 x SL 15-49% (step 2)   (carry next day, exit 10:03)
//   RB Range Breakout (live rules): every reference-window END 09:21-11:30 (start 09:20)
// Realistic costs (₹75/lot round trip + 2 pts slippage), gap-aware stops (page engines).
// Then ranks the timings over Today / 1M / 3M / 1Y / All and saves the leaderboard to "Saved results"
// (the previous leaderboard is replaced).
//   node best_times.js backfill 2024-12-01 2026-12-14     one-time history
//   node best_times.js daily                              cron, weekdays 16:05 (recomputes the last 7 days)
const fs = require('fs'), http = require('http'), path = require('path');
const E = require(process.env.ENGINE || '/root/kite/engine/engine.js');
const DIR = process.env.KITE_DIR || '/root/kite', OUT = path.join(DIR, 'besttimes.json');
const RES = process.env.RESULTS_URL || 'http://127.0.0.1:8080/api/results';
const WARM = 10, LOOK = 12;
const pt = s => { const [h, m] = s.split(':').map(Number); return h * 60 + m; };
const hm = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
const S1T = []; for (let m = pt('09:16'); m <= pt('14:30'); m++) S1T.push(m);
const S1S = []; for (let s = 15; s <= 49; s += 2) S1S.push(s / 100);
const RBT = []; for (let m = pt('09:21'); m <= pt('11:30'); m++) RBT.push(hm(m));
const BASE = { dayMap: { 0: 'NIFTY', 1: 'NIFTY', 2: 'SENSEX', 3: 'SENSEX', 4: 'NIFTY' }, autoExpiry: true, tradeAll: false, candidateInsts: ['NIFTY', 'SENSEX'],
  expiryType: 'nearest', ceOffset: 0, peOffset: 0, lots: 1, brokerage: 75, slippage: 2, capital: 1000000, exitTime: '15:25', carryExitTime: '10:03',
  entryTime: '09:23', slPct: 0.32, reentryMode: 'none', reentrySL: 'pct', maxReentries: 0, carry: 'nextday', vixMode: 'off' };
const RBP = Object.assign({}, BASE, { strategy: 'breakdown', refStart: '09:20', reentryMode: 'original', reentrySL: 'samesl', maxReentries: 50, carry: 'nextday', rbExpMode: 'flat1500', ceOffset: 1 });
const addDays = (d, n) => { const t = new Date(d + 'T00:00:00Z'); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10); };
const iso = d => d.toISOString().slice(0, 10);

async function compute(from, to, store) {
  const segs = E.segments(from, to);
  for (let i = 0; i < segs.length; i++) {
    const [S, Ed] = segs[i];
    const ctx = E.newContext(), SS = ctx.SellerStrats;
    await E.loadRange(ctx, i === 0 ? S : addDays(S, -WARM), addDays(Ed, LOOK) < to ? addDays(Ed, LOOK) : to);
    const sp = Object.assign({}, BASE, { dateFrom: S, dateTo: Ed });
    const dl = SS.dateList(sp);
    SS.resetCache();
    const cells = SS.gridS1(Object.assign({}, sp, { strategy: 'time_based' }), S1T, S1S, true);
    const rb = RBT.map(t => {
      const r = ctx.runBacktest(Object.assign({}, RBP, { refEnd: t, dateFrom: S, dateTo: Ed }));
      const per = r.trades.length ? (r.costs || 0) / r.trades.length : 0, d = {};
      for (const x of r.dailyPnl) d[x.date] = (d[x.date] || 0) + x.pnl - per * (x.nTrades || 0);
      return d;
    });
    dl.forEach((date, k) => {
      const s1 = []; for (let a = 0; a < S1T.length; a++) for (let b = 0; b < S1S.length; b++) s1.push(Math.round(cells[a][b].daily[k]));
      store.days[date] = { s1, rb: rb.map(d => Math.round(d[date] || 0)) };
    });
    console.log('computed', S, '->', Ed, '(' + dl.length + ' days)');
  }
}

function rankBoard(store) {
  const dates = Object.keys(store.days).sort(); if (!dates.length) return null;
  const last = dates[dates.length - 1];
  const back = m => { const t = new Date(last + 'T00:00:00Z'); t.setUTCMonth(t.getUTCMonth() - m); return iso(t); };
  const W = [['Today', last], ['1 month', back(1)], ['3 months', back(3)], ['1 year', back(12)], ['All', '0000']];
  const nT = S1T.length, nS = S1S.length;
  const out = { last, windows: [] };
  for (const [name, since] of W) {
    const ds = name === 'Today' ? [last] : dates.filter(d => d > since);
    const s1 = new Float64Array(nT * nS), rb = new Float64Array(RBT.length);
    for (const d of ds) { const x = store.days[d]; for (let i = 0; i < x.s1.length; i++) s1[i] += x.s1[i]; for (let i = 0; i < x.rb.length; i++) rb[i] += x.rb[i]; }
    const s1p = [], rbp = [];
    for (let a = 0; a < nT; a++) for (let b = 0; b < nS; b++) {             // plateau: 5 minutes x 3 SL neighbourhood
      let s = 0, n = 0; for (let x = a - 2; x <= a + 2; x++) for (let y = b - 1; y <= b + 1; y++) if (x >= 0 && x < nT && y >= 0 && y < nS) { s += s1[x * nS + y]; n++; }
      s1p.push({ t: hm(S1T[a]), sl: Math.round(S1S[b] * 100), net: s1[a * nS + b], plat: s / n });
    }
    for (let a = 0; a < RBT.length; a++) { let s = 0, n = 0; for (let x = a - 2; x <= a + 2; x++) if (x >= 0 && x < RBT.length) { s += rb[x]; n++; } rbp.push({ t: RBT[a], net: rb[a], plat: s / n }); }
    out.windows.push({ name, days: ds.length,
      s1: [...s1p].sort((p, q) => q.net - p.net).slice(0, 10), s1plat: [...s1p].sort((p, q) => q.plat - p.plat).slice(0, 10),
      rb: [...rbp].sort((p, q) => q.net - p.net).slice(0, 10), rbplat: [...rbp].sort((p, q) => q.plat - p.plat).slice(0, 10) });
  }
  return out;
}

const R = v => '₹' + Math.round(v).toLocaleString('en-IN');
const cls = v => v >= 0 ? 'green' : 'red';
function html(b) {
  const tbl = (rows, s1, title) => `<div style="flex:1;min-width:260px"><div style="font-weight:700;margin:6px 0">${title}</div><table><thead><tr><th>#</th><th>${s1 ? 'Entry' : 'Window end'}</th>${s1 ? '<th>SL%</th>' : ''}<th class="right">Net</th><th class="right">Zone avg</th></tr></thead><tbody>` +
    rows.map((r, i) => `<tr><td>${i + 1}</td><td>${s1 ? r.t : '09:20–' + r.t}</td>${s1 ? `<td>${r.sl}</td>` : ''}<td class="right ${cls(r.net)}">${R(r.net)}</td><td class="right">${R(r.plat)}</td></tr>`).join('') + '</tbody></table></div>';
  let h = `<h2 style="margin:4px 0">⏱️ Best timings — updated ${b.last}</h2><p style="font-size:12px;color:#6c7a89">Every entry minute is tested each trading day and saved. Net of ₹75/lot + 2 pts slippage, 1 lot, gap-aware stops, carry next day. "Zone avg" = average of the neighbouring timings (prefer high zone avg over one lucky minute).</p>`;
  for (const w of b.windows) {
    h += `<h3 style="margin:16px 0 4px">${w.name} <span style="font-weight:400;font-size:12px;color:#6c7a89">(${w.days} trading days)</span></h3><div style="display:flex;gap:14px;flex-wrap:wrap">` +
      tbl(w.s1, true, 'Timed straddle (S1) — top by net') + tbl(w.s1plat, true, 'Timed straddle — most stable zones') +
      tbl(w.rb, false, 'Range Breakout — top by net') + tbl(w.rbplat, false, 'Range Breakout — most stable zones') + '</div>';
  }
  return h;
}

function req(method, url, body) {
  return new Promise(res => {
    const u = new URL(url), data = body ? Buffer.from(JSON.stringify(body)) : null;
    const r = http.request({ host: u.hostname, port: u.port, path: u.pathname, method, headers: data ? { 'Content-Type': 'application/json', 'Content-Length': data.length } : {} }, rr => {
      const c = []; rr.on('data', x => c.push(x)); rr.on('end', () => { try { res(JSON.parse(Buffer.concat(c).toString() || 'null')); } catch (e) { res(null); } });
    });
    r.on('error', () => res(null)); if (data) r.write(data); r.end();
  });
}
async function publish(board) {
  const list = await req('GET', RES) || [];
  for (const x of list) if (x && x.kind === 'besttimes') await req('DELETE', RES + '/' + x.id);
  const top = board.windows.find(w => w.name === '3 months') || board.windows[0];
  const r = await req('POST', RES, { meta: { kind: 'besttimes', title: `⏱️ Best timings — S1 ${top.s1plat[0].t}/${top.s1plat[0].sl}% · RB 09:20–${top.rbplat[0].t} (3M zones)`,
    from: Object.keys(store.days).sort()[0], to: board.last, status: 'Daily best-timings update', verdict: null, net: null, dd: null }, html: html(board), charts: [] });
  console.log('saved to Saved results:', r && r.id);
}

let store = { s1Times: S1T.map(hm), s1Sls: S1S, rbTimes: RBT, days: {} };
(async () => {
  if (fs.existsSync(OUT)) store = JSON.parse(fs.readFileSync(OUT, 'utf8'));
  const mode = process.argv[2];
  if (mode === 'backfill') await compute(process.argv[3], process.argv[4], store);
  else if (mode === 'daily') { const to = iso(new Date(Date.now() + 5.5 * 3600e3)); await compute(addDays(to, -7), to, store); }
  else if (mode !== 'publish') { console.log('usage: node best_times.js backfill FROM TO | daily | publish'); process.exit(1); }
  fs.writeFileSync(OUT, JSON.stringify(store));
  const b = rankBoard(store); if (!b) { console.log('no data'); return; }
  const w3 = b.windows.find(w => w.name === '3 months');
  console.log('3M best S1 zone:', w3.s1plat[0], '| best RB zone:', w3.rbplat[0]);
  await publish(b);
})().catch(e => { console.error('FAILED', e); process.exit(1); });
