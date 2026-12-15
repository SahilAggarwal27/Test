/* ================= RESULTS: verdicts + auto-save to server + "Saved results" view =================
   Verdict (per strategy, net of costs, measured back from the last date in the run):
     ✅ Working     = made money over the last 12 M and 6 M, not losing over 3 M, and profit ≥ 1× max drawdown
     ❌ Not working = lost money overall, or lost over both the last 12 M and 6 M
     ⚠️ Weak        = anything in between
   Every finished run is saved on the server (/api/results, behind the login) and can be reopened without re-running. */
(function () {
  if (typeof document === 'undefined') return;
  const $ = id => document.getElementById(id);
  if (window.__resultsUI) return; window.__resultsUI = true;
  const API = location.origin + '/api/results';
  const money = v => '₹' + Math.round(v).toLocaleString('en-IN');

  // ---------- verdict ----------
  const isoMinus = (d, m) => { const t = new Date(d + 'T00:00:00Z'); t.setUTCMonth(t.getUTCMonth() - m); return t.toISOString().slice(0, 10); };
  function verdict(rows) {                       // rows: [{date, pnl}] net, any order
    rows = rows.filter(r => r && r.date).sort((a, b) => a.date < b.date ? -1 : 1);
    if (!rows.length) return null;
    const last = rows[rows.length - 1].date, first = rows[0].date;
    const since = m => { const s = isoMinus(last, m); return rows.reduce((a, r) => a + (r.date > s ? r.pnl : 0), 0); };
    let c = 0, pk = 0, dd = 0; for (const r of rows) { c += r.pnl; pk = Math.max(pk, c); dd = Math.max(dd, pk - c); }
    const m3 = since(3), m6 = since(6), m12 = since(12), ratio = dd > 0 ? c / dd : (c > 0 ? 99 : 0);
    let v = 'weak';
    if (c <= 0 || (m12 <= 0 && m6 <= 0)) v = 'bad';
    else if (m12 > 0 && m6 > 0 && m3 >= 0 && ratio >= 1) v = 'good';
    const short = first > isoMinus(last, 12);
    return { v, net: c, dd, m3, m6, m12, ratio, short, from: first, to: last };
  }
  const BADGE = { good: ['✅ Working', '#1a9850', '#eaf8ee'], weak: ['⚠️ Weak', '#a86b00', '#fff6e5'], bad: ['❌ Not working', '#c0392b', '#fdecea'] };
  const badge = v => v ? `<span style="display:inline-block;padding:2px 8px;border-radius:10px;font-weight:700;font-size:12px;color:${BADGE[v][1]};background:${BADGE[v][2]}">${BADGE[v][0]}</span>` : '';
  const col = v => `<span style="color:${v >= 0 ? '#1a9850' : '#c0392b'}">${money(v)}</span>`;
  window.__verdict = verdict;

  // net daily rows from a page result (costs spread per trade, like the portfolio)
  function netRows(result) {
    const n = (result.trades || []).length, per = n ? (result.costs || 0) / n : 0, by = {};
    for (const d of result.dailyPnl || []) by[d.date] = (by[d.date] || 0) + d.pnl - per * (d.nTrades || 0);
    return Object.keys(by).map(date => ({ date, pnl: by[date] }));
  }
  function verdictBanner(vd) {
    if (!vd) return '';
    return `<div id="rsVerdict" style="display:flex;flex-wrap:wrap;gap:14px;align-items:center;border:1px solid #e5e7eb;border-radius:10px;padding:10px 14px;margin:0 0 14px;background:#fff">
      <div style="font-size:15px;font-weight:700">Verdict ${badge(vd.v)}</div>
      <div style="font-size:13px">Last 3 M: <b>${col(vd.m3)}</b></div><div style="font-size:13px">Last 6 M: <b>${col(vd.m6)}</b></div>
      <div style="font-size:13px">Last 12 M: <b>${col(vd.m12)}</b></div><div style="font-size:13px">Profit ÷ max drawdown: <b>${vd.ratio >= 99 ? '∞' : vd.ratio.toFixed(2)}</b></div>
      ${vd.short ? '<div style="font-size:11px;color:#8a5a00">Less than 12 months of dates — pick a longer range for a fair verdict.</div>' : ''}</div>`;
  }

  // single-run results: add the verdict on top
  if (typeof render === 'function') {
    const _r = render;
    render = function (result, params) {
      _r.apply(this, arguments);
      try {
        if (!result || !result.dailyPnl || !result.dailyPnl.length) return;
        const vd = verdict(netRows(result)); window.__lastVerdict = vd;
        const m = $('main'); if (m && !$('rsVerdict')) m.insertAdjacentHTML('afterbegin', verdictBanner(vd));
      } catch (e) { console.error('verdict', e); }
    };
  }

  // portfolio: add 3M / 6M / 12M / Verdict columns per strategy
  const SS = window.SellerStrats;
  if (SS && SS.overlap) {
    const _o = SS.overlap;
    SS.overlap = function (list) {
      const r = _o.apply(this, arguments);
      try {
        r.verdicts = list.map(x => verdict(Object.keys(x.daily).map(date => ({ date, pnl: x.daily[date] }))));
        r.verdictAll = verdict(r.dates.map((d, k) => ({ date: d, pnl: list.reduce((s, x) => s + (x.daily[d] || 0), 0) })));
        window.__lastPF = r;
      } catch (e) { console.error('pf verdict', e); }
      return r;
    };
  }
  function augmentPortfolio() {
    const m = $('main'), r = window.__lastPF; if (!m || !r || !r.verdicts) return;
    const h2 = m.querySelector('h2'); if (!h2 || h2.textContent.indexOf('Portfolio') !== 0 || m.__pfAug === r) return;
    const tbl = m.querySelector('table'); if (!tbl) return;
    m.__pfAug = r;
    const hr = tbl.querySelector('thead tr'); if (hr) hr.insertAdjacentHTML('beforeend', '<th class="right">Last 3M</th><th class="right">Last 6M</th><th class="right">Last 12M</th><th>Verdict</th>');
    const rows = tbl.querySelectorAll('tbody tr');
    rows.forEach((tr, i) => {
      const vd = i < r.verdicts.length ? r.verdicts[i] : r.verdictAll;
      tr.insertAdjacentHTML('beforeend', vd ? `<td class="right">${col(vd.m3)}</td><td class="right">${col(vd.m6)}</td><td class="right">${col(vd.m12)}</td><td>${badge(vd.v)}</td>` : '<td></td><td></td><td></td><td></td>');
    });
    window.__lastVerdict = r.verdictAll;
  }

  // ---------- snapshot / save / open ----------
  function chartsIn(root) {
    const out = [], inst = (window.Chart && Chart.instances) ? Object.values(Chart.instances) : [];
    const seen = new WeakSet();
    const clean = (k, v) => { if (typeof v === 'function') return undefined; if (v && typeof v === 'object') { if (seen.has(v)) return undefined; seen.add(v); } return v; };
    for (const c of inst) {
      if (!c.canvas || !c.canvas.id || !root.contains(c.canvas)) continue;
      try { out.push({ id: c.canvas.id, cfg: JSON.parse(JSON.stringify({ type: c.config.type, data: c.config.data, options: c.config.options }, clean)) }); } catch (e) {}
    }
    return out;
  }
  let restoring = false, lastSig = '';
  async function saveNow(statusText) {
    const m = $('main'); if (!m || restoring) return;
    const sig = statusText + '|' + m.innerHTML.length; if (sig === lastSig) return; lastSig = sig;
    const st = $('strategy'), task = $('suTask');
    const taskName = task ? task.options[task.selectedIndex].text : '';
    const stratName = st ? st.options[st.selectedIndex].text : '';
    const p = (typeof buildParams === 'function') ? buildParams() : {};
    const isPF = /^Portfolio/.test(statusText);
    const vd = window.__lastVerdict && /^(Done|Portfolio done)/.test(statusText) ? window.__lastVerdict : null;
    const title = isPF ? 'Portfolio — ' + (window.__lastPF ? window.__lastPF.per.map(x => x.name).join(' + ') : '')
      : (taskName && taskName !== 'Run once' ? taskName + ' — ' : '') + stratName;
    const meta = { title: title.slice(0, 200), from: p.dateFrom, to: p.dateTo, carry: p.carry, status: statusText.slice(0, 160), verdict: vd ? vd.v : null, net: vd ? Math.round(vd.net) : null, dd: vd ? Math.round(vd.dd) : null };
    const body = JSON.stringify({ meta, html: m.innerHTML, charts: chartsIn(m), params: p });
    try {
      const r = await fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
      const s = $('status'); if (s && r.ok) s.textContent = statusText + ' · 💾 saved';
    } catch (e) { console.warn('save failed', e); }
  }
  // auto-save whenever a run finishes (watches the status line)
  const stEl = $('status');
  if (stEl) {
    let tmr = null;
    new MutationObserver(() => {
      const t = stEl.textContent || '';
      if (/💾/.test(t) || restoring) return;
      if (/^(Done|Grid done|Portfolio done|Compare done|Sweep done)/.test(t)) { clearTimeout(tmr); tmr = setTimeout(() => { augmentPortfolio(); saveNow(t); }, 900); }
    }).observe(stEl, { childList: true, characterData: true, subtree: true });
  }
  const mainEl = $('main');
  if (mainEl) new MutationObserver(() => augmentPortfolio()).observe(mainEl, { childList: true });

  function rebindTabs(m) {
    m.querySelectorAll('.tab-btn').forEach(b => b.addEventListener('click', () => {
      m.querySelectorAll('.tab-btn').forEach(x => x.classList.remove('active'));
      m.querySelectorAll('.tab-content').forEach(x => x.classList.remove('active'));
      b.classList.add('active'); const t = $('tab-' + b.dataset.tab); if (t) t.classList.add('active');
    }));
  }
  async function openSaved(id) {
    const m = $('main'), s = $('status'); restoring = true;
    try {
      const r = await fetch(API + '/' + id, { cache: 'no-store' }); if (!r.ok) throw new Error('HTTP ' + r.status);
      const d = await r.json();
      m.innerHTML = `<div style="font-size:12px;color:#1f3a5f;background:#eef3fb;border:1px solid #cdddf3;border-radius:6px;padding:6px 10px;margin-bottom:10px">📁 Saved result · ${d.meta.saved} · ${fmtD(d.meta.from || '')} → ${fmtD(d.meta.to || '')} · not re-run &nbsp; <a href="#" id="rsBack">← back to list</a></div>` + d.html;
      for (const c of d.charts || []) { const cv = m.querySelector('#' + CSS.escape(c.id)); if (cv && window.Chart) { try { const old = Chart.getChart(cv); if (old) old.destroy(); new Chart(cv.getContext('2d'), c.cfg); } catch (e) {} } }
      rebindTabs(m);
      const back = $('rsBack'); if (back) back.addEventListener('click', e => { e.preventDefault(); showList(); });
      if (s) s.textContent = 'Opened saved result: ' + d.meta.title;
    } catch (e) { if (s) s.textContent = 'Could not open saved result (' + e.message + ')'; }
    setTimeout(() => { restoring = false; }, 500);
  }
  async function showList() {
    const m = $('main'), s = $('status'); restoring = true;
    let list = [];
    try { const r = await fetch(API, { cache: 'no-store' }); if (!r.ok) throw new Error('HTTP ' + r.status); list = await r.json(); }
    catch (e) { m.innerHTML = `<div class="empty"><h2>Saved results not available</h2><p>The server part isn't set up yet (${e.message}).</p></div>`; setTimeout(() => { restoring = false; }, 300); return; }
    const rows = list.map(x => `<tr data-id="${x.id}">
      <td style="white-space:nowrap">${x.saved || ''}</td><td>${(x.title || '').replace(/</g, '&lt;')}<div style="font-size:11px;color:#6c7a89">${(x.status || '').replace(/</g, '&lt;')}</div></td>
      <td style="white-space:nowrap">${fmtD(x.from || '')} → ${fmtD(x.to || '')}</td>
      <td class="right">${x.net != null ? col(x.net) : '—'}</td><td class="right">${x.dd != null ? '<span style="color:#c0392b">' + money(-x.dd) + '</span>' : '—'}</td>
      <td>${badge(x.verdict)}</td>
      <td style="white-space:nowrap"><button class="rsOpen" style="padding:4px 10px;width:auto;margin:0">Open</button> <button class="rsDel" style="padding:4px 10px;width:auto;margin:0;background:#fff;color:#c0392b;border:1px solid #e6b0aa">Delete</button></td></tr>`).join('');
    m.innerHTML = `<h2 style="margin:4px 0">📁 Saved results <span style="font-size:13px;font-weight:400;color:#6c7a89">(${list.length}) — every finished run is saved here automatically</span></h2>
      <div style="display:flex;gap:8px;align-items:center;margin:8px 0"><input id="rsFilter" placeholder="Filter by name…" style="max-width:280px"><select id="rsVerd" style="width:auto"><option value="">All verdicts</option><option value="good">✅ Working</option><option value="weak">⚠️ Weak</option><option value="bad">❌ Not working</option></select></div>
      ${list.length ? `<table id="rsTable"><thead><tr><th>Saved</th><th>What</th><th>Dates</th><th class="right">Net</th><th class="right">Max DD</th><th>Verdict</th><th></th></tr></thead><tbody>${rows}</tbody></table>` : '<div class="empty"><p>Nothing saved yet — run any backtest and it appears here.</p></div>'}`;
    const filt = () => { const q = ($('rsFilter').value || '').toLowerCase(), v = $('rsVerd').value;
      m.querySelectorAll('#rsTable tbody tr').forEach((tr, i) => { const x = list[i]; tr.style.display = ((x.title || '').toLowerCase().includes(q) && (!v || x.verdict === v)) ? '' : 'none'; }); };
    if ($('rsFilter')) { $('rsFilter').addEventListener('input', filt); $('rsVerd').addEventListener('change', filt); }
    m.querySelectorAll('.rsOpen').forEach(b => b.addEventListener('click', () => openSaved(b.closest('tr').dataset.id)));
    m.querySelectorAll('.rsDel').forEach(b => b.addEventListener('click', async () => {
      if (b.dataset.armed !== '1') { b.dataset.armed = '1'; b.textContent = 'Sure?'; setTimeout(() => { b.dataset.armed = ''; b.textContent = 'Delete'; }, 3000); return; }
      const tr = b.closest('tr'); try { const r = await fetch(API + '/' + tr.dataset.id, { method: 'DELETE' }); if (r.ok) tr.remove(); } catch (e) {}
    }));
    if (s) s.textContent = 'Saved results: ' + list.length;
    setTimeout(() => { restoring = false; }, 300);
  }
  window.__showSavedResults = showList;

  // button under Run
  const anchor = $('sweepBtn') || $('runBtn');
  if (anchor && !$('rsListBtn')) {
    anchor.insertAdjacentHTML('afterend', '<button type="button" id="rsListBtn" style="margin-top:8px;background:#fff;color:#1f3a5f;border:1px solid #c9d6e8">📁 Saved results</button>');
    $('rsListBtn').addEventListener('click', showList);
  }
})();
