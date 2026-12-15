#!/usr/bin/env node
// Run every strategy together on the server (no browser) and print a scoreboard; also saves it to Saved results.
//   node run_all.js 2024-12-15 2026-12-14 [same|nextday]
// Uses the page's own engines (loaded via engine.js), same costs as the page defaults.
const http = require('http');
const E = require('/root/kite/engine/engine.js');
const [from, to, carry = 'nextday'] = process.argv.slice(2);
if (!from || !to) { console.log('usage: node run_all.js FROM TO [same|nextday]'); process.exit(1); }
const LINES = ['S1 09:23 32', 'S1 09:33 23', 'S2 09:20 31', 'S3 09:20 18 Tue', 'RB 09:20-10:05'];
const iso = (d, m) => { const t = new Date(d + 'T00:00:00Z'); t.setUTCMonth(t.getUTCMonth() - m); return t.toISOString().slice(0, 10); };
function verdict(daily) {
  const rows = Object.keys(daily).sort().map(d => [d, daily[d]]); if (!rows.length) return null;
  const last = rows[rows.length - 1][0], since = m => { const s = iso(last, m); return rows.reduce((a, r) => a + (r[0] > s ? r[1] : 0), 0); };
  let c = 0, pk = 0, dd = 0, w = 0, worst = 0; for (const [, v] of rows) { c += v; pk = Math.max(pk, c); dd = Math.max(dd, pk - c); if (v > 0) w++; worst = Math.min(worst, v); }
  const m3 = since(3), m6 = since(6), m12 = since(12), ratio = dd > 0 ? c / dd : (c > 0 ? 99 : 0);
  let v = 'WEAK'; if (c <= 0 || (m12 <= 0 && m6 <= 0)) v = 'NOT WORKING'; else if (m12 > 0 && m6 > 0 && m3 >= 0 && ratio >= 1) v = 'WORKING';
  return { v, net: c, dd, m3, m6, m12, ratio, days: rows.length, win: w / rows.length * 100, worst };
}
const R = n => Math.round(n).toLocaleString('en-IN');
(async () => {
  const ctx = E.newContext();
  process.stdout.write('loading ' + from + ' -> ' + to + ' ');
  await E.loadRange(ctx, from, to, () => process.stdout.write('.'));
  console.log(' done');
  const SS = ctx.SellerStrats;
  const base = { dayMap: { 0: 'NIFTY', 1: 'NIFTY', 2: 'SENSEX', 3: 'SENSEX', 4: 'NIFTY' }, autoExpiry: true, tradeAll: false, candidateInsts: ['NIFTY', 'SENSEX'],
    dateFrom: from, dateTo: to, expiryType: 'nearest', ceOffset: 0, peOffset: 0, lots: 1, brokerage: 1, slippage: 1, capital: 200000,
    exitTime: '15:25', carryExitTime: '10:03', entryTime: '09:23', slPct: 0.32, reentryMode: 'none', reentrySL: 'pct', maxReentries: 0,
    carry, refStart: '09:20', refEnd: '10:05', vixMode: 'off', refTime: '09:20', refMode: 'candle', revMode: 'reflow', reSlPct: 0.18 };
  const list = [];
  for (const line of LINES) {
    const o = SS.parseLine(line); process.stdout.write('running ' + line + ' ... ');
    try { SS.resetCache(); const daily = SS.runLine(o.kind === 'S3' ? { ...base, maxReentries: 1 } : base, o); list.push({ name: line, daily }); console.log('ok'); }
    catch (e) { console.log('ERROR ' + e.message); }
  }
  const comb = {}; for (const x of list) for (const d in x.daily) comb[d] = (comb[d] || 0) + x.daily[d];
  const rows = list.map(x => ({ name: x.name, ...verdict(x.daily) })).concat([{ name: 'COMBINED', ...verdict(comb) }]);
  const ov = SS.overlap(list);
  console.log('\n' + from + ' -> ' + to + ' | ' + carry + ' | net of costs (1 lot) | NAME | NET | MAX DD | WORST DAY | WIN% | 3M | 6M | 12M | NET/DD | VERDICT');
  for (const r of rows) console.log([r.name.padEnd(16), R(r.net).padStart(10), R(-r.dd).padStart(10), R(r.worst).padStart(9), r.win.toFixed(0).padStart(3) + '%', R(r.m3).padStart(9), R(r.m6).padStart(9), R(r.m12).padStart(9), (r.ratio >= 99 ? 'inf' : r.ratio.toFixed(2)).padStart(6), r.v].join(' | '));
  console.log('\nOVERLAP (both lost / either lost):');
  ov.per.forEach((x, i) => console.log(x.name.padEnd(16) + ' ' + ov.both[i].map((v, j) => i === j ? '  -- ' : (v * 100).toFixed(0).padStart(4) + '%').join(' ')));
  // save to Saved results
  const td = s => '<td>' + s + '</td>', tr = r => '<tr>' + [r.name, '₹' + R(r.net), '₹' + R(-r.dd), '₹' + R(r.worst), r.win.toFixed(0) + '%', '₹' + R(r.m3), '₹' + R(r.m6), '₹' + R(r.m12), r.ratio >= 99 ? '∞' : r.ratio.toFixed(2), r.v].map(td).join('') + '</tr>';
  const html = '<h2>All strategies — server run</h2><p style="font-size:12px;color:#6c7a89">' + from + ' → ' + to + ' · ' + carry + ' · net of costs · 1 lot</p><table><thead><tr><th>Strategy</th><th>Net</th><th>Max DD</th><th>Worst day</th><th>Win%</th><th>Last 3M</th><th>Last 6M</th><th>Last 12M</th><th>Net/DD</th><th>Verdict</th></tr></thead><tbody>' + rows.map(tr).join('') + '</tbody></table>';
  const c = rows[rows.length - 1], vmap = { 'WORKING': 'good', 'WEAK': 'weak', 'NOT WORKING': 'bad' };
  const body = JSON.stringify({ meta: { title: 'All strategies — server run (' + LINES.join(' + ') + ')', from, to, carry, status: 'Server run', verdict: vmap[c.v], net: Math.round(c.net), dd: Math.round(c.dd) }, html, charts: [] });
  await new Promise(res => { const rq = http.request({ host: '127.0.0.1', port: 8080, path: '/api/results', method: 'POST', headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) } }, r => { r.resume(); r.on('end', res); }); rq.on('error', res); rq.end(body); });
  console.log('\nsaved to Saved results');
})().catch(e => { console.error('FAILED', e); process.exit(1); });
