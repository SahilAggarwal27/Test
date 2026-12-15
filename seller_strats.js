/* ================= SELLER STRATEGIES (S1 grid, S2 sell-below-low + reverse, S3 day-high straddle) =================
   Browser-only engines (the cloud /backtest engine doesn't know these). Same-day intraday, exit at Exit time.
   S1  Timed straddle: existing "Time-Based" strategy; this adds a fast entry-time x SL% grid sweep.
   S2  Sell-below-low + reverse: ATM fixed at Ref time; ref low = Ref-candle low (or 09:15->Ref window low).
       Sell a leg when its premium breaks below the ref low (fill = low). SL = SL% on that premium.
       On SL -> REVERSE: buy the same option at the SL price; its stop = ref low (or the low of the SL candle).
   S3  Day-high straddle: sell ATM CE+PE at Entry time. First SL = that leg's day high so far (09:15 -> entry).
       On SL -> re-sell at the next bar's price with SL = Re-entry SL% (default 18%), up to Max re-entries.
   Fills: SL fills at the SL level; entries/stops are checked from the bar AFTER entry (no same-bar SL). */
(function (root) {
  const SS = {};

  SS.instsFor = function (date, p) {
    if (!GROUPED[date]) return [];
    const dayIdx = (new Date(date).getDay() + 6) % 7;
    if (p.tradeAll) return ['NIFTY', 'SENSEX', 'NIFTYBANK'].filter(c => SPECS[c] && GROUPED[date][c]);
    if (p.autoExpiry) {
      let pick = pickByExpiry(date, p.candidateInsts);
      if (!pick && (dayIdx in p.dayMap)) pick = p.dayMap[dayIdx];
      return pick ? [pick] : [];
    }
    return (dayIdx in p.dayMap) ? [p.dayMap[dayIdx]] : [];
  };

  // spot -> ATM at a given minute (any strike row carrying spot)
  SS.atmAt = function (date, inst, time) {
    const g = GROUPED[date] && GROUPED[date][inst], spec = SPECS[inst];
    if (!g || !spec) return null;
    for (const s in g) { const row = g[s].find(r => r.time === time); if (row && row.spot != null) return Math.round(row.spot / spec.step) * spec.step; }
    return null;
  };

  SS.expFor = function (date, inst, strike, type) {
    const g = GROUPED[date] && GROUPED[date][inst] && GROUPED[date][inst][strike];
    if (!g) return null;
    const exps = [...new Set(g.map(r => r.exp).filter(Boolean))].sort();
    return exps.length ? pickExpiry(exps, date, type || 'nearest') : '';
  };

  // cached leg series: [{time, m, p, h, l}] sorted by minute
  let CACHE = null;
  SS.resetCache = () => { CACHE = new Map(); };
  SS.leg = function (date, inst, strike, exp, side) {
    const k = date + '|' + inst + '|' + strike + '|' + exp + '|' + side;
    if (CACHE && CACHE.has(k)) return CACHE.get(k);
    const s = ceLeg(date, inst, strike, exp, side).map(r => ({ time: r.time, m: parseTime(r.time), p: r.p, h: r.h, l: r.l }));
    if (CACHE) CACHE.set(k, s);
    return s;
  };

  SS.costOf = function (trades, p) {
    let c = 0;
    for (const t of trades) { const lq = SPECS[t.instrument] ? SPECS[t.instrument].lot : 0; c += p.brokerage * p.lots + p.slippage * lq * p.lots; }
    return c;
  };

  // ---------- S2 leg ----------
  // ser = bars strictly after ref time, up to exit. Returns trades (points * lot).
  SS.s2Leg = function (ser, refLow, slPct, revMode, lot) {
    const out = [];
    let st = 'flat', ep = 0, et = null, sl = 0, stop = 0;
    for (let i = 0; i < ser.length; i++) {
      const r = ser[i];
      if (st === 'short') {
        if (r.h >= sl) {
          out.push({ side: 'S', et, ep, xt: r.time, xp: sl, reason: 'SL', pnl: (ep - sl) * lot });
          if (revMode === 'off') { st = 'done'; break; }
          st = 'long'; ep = sl; et = r.time;
          stop = (revMode === 'candle') ? r.l : refLow;
          if (!(stop < ep)) stop = refLow;
        }
      } else if (st === 'long') {
        if (r.l <= stop) { out.push({ side: 'B', et, ep, xt: r.time, xp: stop, reason: 'REV-SL', pnl: (stop - ep) * lot }); st = 'done'; break; }
      } else if (st === 'flat') {
        if (r.l <= refLow) { st = 'short'; ep = refLow; et = r.time; sl = refLow * (1 + slPct); }
      }
    }
    const last = ser[ser.length - 1];
    if (last && st === 'short') out.push({ side: 'S', et, ep, xt: last.time, xp: last.p, reason: 'EOD', pnl: (ep - last.p) * lot });
    if (last && st === 'long') out.push({ side: 'B', et, ep, xt: last.time, xp: last.p, reason: 'REV-EOD', pnl: (last.p - ep) * lot });
    return out;
  };

  // ---------- S3 leg ----------
  // ser = bars from the entry bar (inclusive) to exit; dayHigh = max high 09:15..entry bar.
  SS.s3Leg = function (ser, dayHigh, reSlPct, maxRe, lot) {
    const out = [];
    if (ser.length < 2) return out;
    let inPos = true, ep = ser[0].p, et = ser[0].time, sl = Math.max(dayHigh, ep), re = 0, pendingRe = false, tag = 'SL-DayHigh';
    for (let i = 1; i < ser.length; i++) {
      const r = ser[i];
      if (pendingRe) { pendingRe = false; inPos = true; ep = r.p; et = r.time; sl = ep * (1 + reSlPct); tag = 'SL-' + Math.round(reSlPct * 100) + '%'; continue; }
      if (inPos && r.h >= sl) {
        out.push({ side: 'S', et, ep, xt: r.time, xp: sl, reason: tag, pnl: (ep - sl) * lot });
        inPos = false;
        if (re < maxRe) { re++; pendingRe = true; } else break;
      }
    }
    const last = ser[ser.length - 1];
    if (inPos) out.push({ side: 'S', et, ep, xt: last.time, xp: last.p, reason: 'EOD', pnl: (ep - last.p) * lot });
    return out;
  };

  // ---------- day setup shared by S2/S3 ----------
  function legsFor(date, inst, p, anchor) {
    const spec = SPECS[inst];
    const atm = SS.atmAt(date, inst, anchor); if (atm === null) return null;
    const ceS = atm + (p.ceOffset || 0) * spec.step, peS = atm + (p.peOffset || 0) * spec.step;
    const exp = SS.expFor(date, inst, ceS, p.expiryType); if (exp === null) return null;
    const ce = SS.leg(date, inst, ceS, exp, 'CE'), pe = SS.leg(date, inst, peS, exp, 'PE');
    if (!ce.length || !pe.length) return null;
    return { atm, legs: [['CE', ce, ceS], ['PE', pe, peS]] };
  }

  function dateList(p) {
    const f = (p.dateFrom || '').trim(), t = (p.dateTo || '').trim();
    return Object.keys(GROUPED).sort().filter(d => (!f || d >= f) && (!t || d <= t));
  }

  function finish(trades, dailyPnl, p) { return { trades, dailyPnl, costs: SS.costOf(trades, p), carrySkips: 0 }; }
  const DOW = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

  SS.runS2 = function (p) {
    const trades = [], dailyPnl = [];
    const refM = parseTime(p.refTime || '09:20'), exitM = parseTime(p.exitTime), openM = parseTime('09:15');
    for (const date of dateList(p)) for (const inst of SS.instsFor(date, p)) {
      if (!SPECS[inst]) continue;
      const L = legsFor(date, inst, p, p.refTime || '09:20'); if (!L) continue;
      const lot = lotFor(inst, date) * p.lots, dt = [];
      for (const [nm, ser, strike] of L.legs) {
        let refLow = null;
        for (const r of ser) {
          if (p.refMode === 'window' ? (r.m >= openM && r.m <= refM) : (r.m === refM)) { if (refLow === null || r.l < refLow) refLow = r.l; }
        }
        if (refLow === null || !(refLow > 0)) continue;
        const win = ser.filter(r => r.m > refM && r.m <= exitM);
        if (!win.length) continue;
        for (const t of SS.s2Leg(win, refLow, p.slPct, p.revMode || 'reflow', lot))
          dt.push({ ...t, date, exitDate: date, instrument: inst, leg: nm + (t.side === 'B' ? ' (rev BUY)' : ''), strike });
      }
      if (!dt.length) continue;
      trades.push(...dt);
      dailyPnl.push({ date, dow: DOW[(new Date(date).getDay() + 6) % 7], instrument: inst, atm: L.atm, pnl: dt.reduce((s, t) => s + t.pnl, 0), nTrades: dt.length, slHits: dt.filter(t => t.reason === 'SL').length });
    }
    return finish(trades, dailyPnl, p);
  };

  SS.runS3 = function (p) {
    const trades = [], dailyPnl = [];
    const entM = parseTime(p.entryTime), exitM = parseTime(p.exitTime), openM = parseTime('09:15');
    for (const date of dateList(p)) for (const inst of SS.instsFor(date, p)) {
      if (!SPECS[inst]) continue;
      const L = legsFor(date, inst, p, p.entryTime); if (!L) continue;
      const lot = lotFor(inst, date) * p.lots, dt = [];
      for (const [nm, ser, strike] of L.legs) {
        let dh = null;
        for (const r of ser) if (r.m >= openM && r.m <= entM) { if (dh === null || r.h > dh) dh = r.h; }
        const win = ser.filter(r => r.m >= entM && r.m <= exitM);
        if (dh === null || win.length < 2 || win[0].m !== entM) continue;
        for (const t of SS.s3Leg(win, dh, p.reSlPct, p.maxReentries, lot))
          dt.push({ ...t, date, exitDate: date, instrument: inst, leg: nm, strike });
      }
      if (!dt.length) continue;
      trades.push(...dt);
      dailyPnl.push({ date, dow: DOW[(new Date(date).getDay() + 6) % 7], instrument: inst, atm: L.atm, pnl: dt.reduce((s, t) => s + t.pnl, 0), nTrades: dt.length, slHits: dt.filter(t => /^SL/.test(t.reason)).length });
    }
    return finish(trades, dailyPnl, p);
  };

  // ---------- grid helpers ----------
  function newCell() { return { net: 0, cum: 0, peak: 0, dd: 0, days: 0, wins: 0, trades: 0 }; }
  function addDay(c, pnl, nTr) { c.net += pnl; c.cum += pnl; if (c.cum > c.peak) c.peak = c.cum; if (c.peak - c.cum > c.dd) c.dd = c.peak - c.cum; c.days++; if (pnl > 0) c.wins++; c.trades += nTr; }
  function rng(a, b, s) { const o = []; for (let x = a; x <= b + 1e-9; x += s) o.push(x); return o; }

  // S1 fast grid: same-day, no re-entry. P&L per leg = SL hit ? ep - SL : ep - exitClose.
  // Uses suffix max of highs after the entry bar, so each (time, SL) cell is O(1) per day/leg.
  SS.gridS1 = function (p, times, sls) {
    const exitM = parseTime(p.exitTime);
    const cells = times.map(() => sls.map(newCell));
    const perTradeCost = inst => p.brokerage * p.lots + p.slippage * (SPECS[inst] ? SPECS[inst].lot : 0) * p.lots;
    for (const date of dateList(p)) {
      const insts = SS.instsFor(date, p);
      const dayP = times.map(() => sls.map(() => [0, 0]));     // [pnl, trades]
      let any = false;
      for (const inst of insts) {
        const spec = SPECS[inst]; if (!spec || !GROUPED[date][inst]) continue;
        const lot = lotFor(inst, date) * p.lots, cst = perTradeCost(inst);
        const prep = {};                                         // strike|side -> {byM, sufMax, lastP}
        const getLeg = (strike, side) => {
          const k = strike + side; if (prep[k]) return prep[k];
          const exp = SS.expFor(date, inst, strike, p.expiryType);
          const ser = exp === null ? [] : SS.leg(date, inst, strike, exp, side).filter(r => r.m <= exitM);
          const n = ser.length, suf = new Array(n + 1); suf[n] = -Infinity;
          for (let i = n - 1; i >= 0; i--) suf[i] = Math.max(suf[i + 1], ser[i].h);
          const idx = {}; ser.forEach((r, i) => idx[r.m] = i);
          return (prep[k] = { ser, suf, idx });
        };
        for (let ti = 0; ti < times.length; ti++) {
          const tm = times[ti], tstr = minToHHMM(tm);
          const atm = SS.atmAt(date, inst, tstr); if (atm === null) continue;
          const legs = [getLeg(atm + (p.ceOffset || 0) * spec.step, 'CE'), getLeg(atm + (p.peOffset || 0) * spec.step, 'PE')];
          const ok = legs.every(L => L.idx[tm] != null && L.idx[tm] < L.ser.length - 1);
          if (!ok) continue;
          any = true;
          for (const L of legs) {
            const i0 = L.idx[tm], ep = L.ser[i0].p, mx = L.suf[i0 + 1], lastP = L.ser[L.ser.length - 1].p;
            for (let si = 0; si < sls.length; si++) {
              const sl = ep * (1 + sls[si]);
              const pnl = (mx >= sl) ? (ep - sl) : (ep - lastP);
              dayP[ti][si][0] += pnl * lot - cst; dayP[ti][si][1] += 1;
            }
          }
        }
      }
      if (!any) continue;
      for (let ti = 0; ti < times.length; ti++) for (let si = 0; si < sls.length; si++)
        if (dayP[ti][si][1]) addDay(cells[ti][si], dayP[ti][si][0], dayP[ti][si][1]);
    }
    return cells;
  };

  // S2 grid (ref time x SL%): brute force via the S2 engine with cached series.
  SS.gridS2 = async function (p, times, sls, onProg) {
    const cells = [];
    for (let ti = 0; ti < times.length; ti++) {
      const row = [];
      for (let si = 0; si < sls.length; si++) {
        const r = SS.runS2({ ...p, refTime: minToHHMM(times[ti]), slPct: sls[si] });
        const c = newCell(); const byDay = {};
        for (const t of r.trades) { const k = t.date; byDay[k] = byDay[k] || [0, 0]; byDay[k][0] += t.pnl - SS.costOf([t], p); byDay[k][1]++; }
        for (const d of Object.keys(byDay).sort()) addDay(c, byDay[d][0], byDay[d][1]);
        row.push(c);
      }
      cells.push(row);
      if (onProg) { onProg((ti + 1) / times.length); await new Promise(res => setTimeout(res, 0)); }
    }
    return cells;
  };

  // plateau = mean net of the 3x3 neighbourhood (rewards stable zones over lucky single cells)
  SS.plateau = function (cells) {
    return cells.map((row, i) => row.map((c, j) => {
      let s = 0, n = 0;
      for (let a = i - 1; a <= i + 1; a++) for (let b = j - 1; b <= j + 1; b++) if (cells[a] && cells[a][b]) { s += cells[a][b].net; n++; }
      return s / n;
    }));
  };
  SS.rng = rng;
  root.SellerStrats = SS;
})(typeof window !== 'undefined' ? window : globalThis);

/* ---------------- UI wiring (browser only) ---------------- */
(function () {
  if (typeof document === 'undefined') return;
  const SS = window.SellerStrats;
  const sel = document.getElementById('strategy');
  if (!sel || sel.__sellerHook) return;
  sel.__sellerHook = true;

  sel.insertAdjacentHTML('beforeend',
    '<option value="sbl_reverse">S2 · Sell below the 9:20 low → on SL, reverse (buy) with stop at the low</option>' +
    '<option value="dayhigh_straddle">S3 · ATM straddle, SL = day high → re-sell with 18% SL (Tuesday)</option>');

  const slField = document.getElementById('slField');
  slField.insertAdjacentHTML('afterend', `
    <div id="s2Fields" style="display:none">
      <label>S2 · Ref time (low taken here; ATM fixed here)</label>
      <input type="text" id="s2RefTime" value="09:20">
      <label>S2 · Ref low</label>
      <select id="s2RefMode"><option value="candle" selected>Low of the ref-time candle (≈ 9:20:25 low)</option><option value="window">Lowest low 09:15 → ref time</option></select>
      <label>S2 · Reverse after SL</label>
      <select id="s2RevMode"><option value="reflow" selected>Buy same option · stop = ref low</option><option value="candle">Buy same option · stop = low of the SL candle</option><option value="off">Off (no reverse)</option></select>
    </div>
    <div id="s3Fields" style="display:none">
      <label>S3 · Re-entry SL %: <span class="range-value" id="s3ReSlLabel">18</span>%</label>
      <input type="range" id="s3ReSl" min="5" max="60" value="18">
      <span style="font-size:11px;color:#6c7a89">First SL = each leg's day high (09:15 → entry). After it hits, re-sell at the next bar with this SL. Uses "Max re-entries per leg".</span>
    </div>`);
  document.getElementById('s3ReSl').addEventListener('input', e => document.getElementById('s3ReSlLabel').textContent = e.target.value);

  const sweepMode = document.getElementById('sweepMode');
  sweepMode.insertAdjacentHTML('beforeend',
    '<option value="gridS1">S1 Time-Based — grid: entry time × SL%</option>' +
    '<option value="gridS2">S2 Sell-Below-Low — grid: ref time × SL%</option>');
  sweepMode.insertAdjacentHTML('afterend', `
    <div id="gridFields" style="display:none;margin-top:6px">
      <div class="time-row"><label style="font-weight:400;font-size:12px;flex:0 0 auto">Time from</label><input type="text" id="gridFrom" value="09:16" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">to</label><input type="text" id="gridTo" value="14:30" style="flex:1"></div>
      <div class="time-row" style="margin-top:4px"><label style="font-weight:400;font-size:12px;flex:0 0 auto">SL% from</label><input type="number" id="gridSlMin" value="15" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">to</label><input type="number" id="gridSlMax" value="60" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">step</label><input type="number" id="gridSlStep" value="1" min="1" style="flex:1"></div>
      <span style="font-size:11px;color:#6c7a89">Time step = "step min" above. S1 grid: same-day, no re-entry. S2 grid is slower — keep it ~09:16–10:30.</span>
    </div>`);
  const syncGrid = () => { document.getElementById('gridFields').style.display = /^grid/.test(sweepMode.value) ? 'block' : 'none'; };
  sweepMode.addEventListener('change', syncGrid);

  sel.addEventListener('change', () => {
    const v = sel.value;
    document.getElementById('s2Fields').style.display = (v === 'sbl_reverse') ? 'block' : 'none';
    document.getElementById('s3Fields').style.display = (v === 'dayhigh_straddle') ? 'block' : 'none';
    if (v === 'sbl_reverse') {
      document.getElementById('timeFields').style.display = 'none';
      document.getElementById('slField').style.display = 'block';
      document.getElementById('slNote').style.display = 'none';
      document.getElementById('slPct').value = 31; document.getElementById('slLabel').textContent = '31';
      sweepMode.value = 'gridS2';
    } else if (v === 'dayhigh_straddle') {
      document.getElementById('timeFields').style.display = 'block';
      document.getElementById('slField').style.display = 'none';
      document.getElementById('maxReentries').value = 1;
    } else if (v === 'time_based') {
      sweepMode.value = 'gridS1';
    }
    if (v === 'sbl_reverse' || v === 'dayhigh_straddle') {
      const sd = document.querySelector('input[name=carry][value=same]'); if (sd) sd.checked = true;
      const cw = document.getElementById('carryExitWrap'); if (cw) cw.style.display = 'none';
    }
    syncGrid();
  });
  try { const sv = localStorage.getItem('bt_strategy'); if (sv === 'sbl_reverse' || sv === 'dayhigh_straddle') { sel.value = sv; sel.dispatchEvent(new Event('change')); } } catch (e) {}

  function params() {
    const p = buildParams();
    p.refTime = (document.getElementById('s2RefTime').value || '09:20').trim();
    p.refMode = document.getElementById('s2RefMode').value;
    p.revMode = document.getElementById('s2RevMode').value;
    p.reSlPct = parseInt(document.getElementById('s3ReSl').value) / 100;
    p.carry = 'same';
    return p;
  }
  const status = t => { document.getElementById('status').textContent = t; };

  // intercept Run for S2/S3 (capture phase, before the page's own Run handler)
  document.addEventListener('click', async e => {
    if (!e.target.closest || !e.target.closest('#runBtn')) return;
    const v = sel.value;
    if (v !== 'sbl_reverse' && v !== 'dayhigh_straddle') return;
    e.stopPropagation(); e.preventDefault();
    const p = params();
    status('Loading…');
    await ensureRangeLoaded(p.dateFrom, p.dateTo);
    if (!GROUPED) { status('No data loaded.'); return; }
    setTimeout(() => {
      try {
        SS.resetCache();
        const r = (v === 'sbl_reverse') ? SS.runS2(p) : SS.runS3(p);
        render(r, p);
        status(`Done · ${r.dailyPnl.length} days · ${r.trades.length} trades (${v === 'sbl_reverse' ? 'S2' : 'S3'}, local)`);
      } catch (err) { console.error(err); status('Error: ' + err.message); }
    }, 30);
  }, true);

  // intercept Sweep for the grid modes
  document.addEventListener('click', async e => {
    if (!e.target.closest || !e.target.closest('#sweepBtn')) return;
    const mode = sweepMode.value;
    if (!/^grid/.test(mode)) return;
    e.stopPropagation(); e.preventDefault();
    const p = params();
    const step = Math.max(1, parseInt(document.getElementById('sweepStep').value) || 1);
    const times = SS.rng(parseTime(document.getElementById('gridFrom').value || '09:16'), parseTime(document.getElementById('gridTo').value || '14:30'), step);
    const s0 = +document.getElementById('gridSlMin').value || 15, s1 = +document.getElementById('gridSlMax').value || 60, ss = Math.max(1, +document.getElementById('gridSlStep').value || 1);
    const sls = SS.rng(s0, s1, ss).map(x => Math.round(x) / 100);
    status('Loading…');
    await ensureRangeLoaded(p.dateFrom, p.dateTo);
    if (!GROUPED) { status('No data loaded.'); return; }
    SS.resetCache();
    const t0 = Date.now();
    status(`Running ${times.length * sls.length} combinations…`);
    await new Promise(r => setTimeout(r, 30));
    try {
      const cells = (mode === 'gridS1') ? SS.gridS1(p, times, sls)
        : await SS.gridS2(p, times, sls, f => status(`S2 grid… ${Math.round(f * 100)}%`));
      renderGrid(cells, times, sls, mode, p);
      status(`Grid done · ${times.length}×${sls.length} = ${times.length * sls.length} combos · ${((Date.now() - t0) / 1000).toFixed(1)}s`);
    } catch (err) { console.error(err); status('Error: ' + err.message); }
    SS.resetCache();
  }, true);

  function renderGrid(cells, times, sls, mode, p) {
    const plat = SS.plateau(cells);
    const flat = [];
    cells.forEach((row, i) => row.forEach((c, j) => { if (c.days) flat.push({ t: minToHHMM(times[i]), sl: Math.round(sls[j] * 100), c, plat: plat[i][j] }); }));
    const main = document.getElementById('main');
    if (!flat.length) { main.innerHTML = '<div class="empty"><h2>No grid results</h2><p>Check dates / trading-day grid / data.</p></div>'; return; }
    let mx = 0; flat.forEach(x => mx = Math.max(mx, Math.abs(x.c.net)));
    const col = v => { const a = Math.min(1, Math.abs(v) / (mx || 1)); return v >= 0 ? `rgba(26,152,80,${0.12 + 0.78 * a})` : `rgba(214,39,40,${0.12 + 0.78 * a})`; };
    const byNet = [...flat].sort((a, b) => b.c.net - a.c.net).slice(0, 25);
    const byPlat = [...flat].sort((a, b) => b.plat - a.plat).slice(0, 25);
    const calmar = x => x.c.dd > 0 ? (x.c.net / x.c.dd).toFixed(2) : '∞';
    const tbl = (arr, title) => `<div style="flex:1;min-width:320px"><h3 style="margin:8px 0">${title}</h3><table><thead><tr><th>Time</th><th class="center">SL%</th><th class="right">Net</th><th class="right">Plateau</th><th class="right">Max DD</th><th class="center">Net/DD</th><th class="center">Win%</th></tr></thead><tbody>` +
      arr.map(x => `<tr><td>${x.t}</td><td class="center">${x.sl}</td><td class="right ${x.c.net > 0 ? 'green' : 'red'}">${fmt(x.c.net)}</td><td class="right">${fmt(x.plat)}</td><td class="right red">${x.c.dd ? fmt(-x.c.dd) : fmt(0)}</td><td class="center">${calmar(x)}</td><td class="center">${(x.c.wins / x.c.days * 100).toFixed(0)}%</td></tr>`).join('') + '</tbody></table></div>';
    const head = '<tr><th style="position:sticky;left:0;background:#1f3a5f;color:#fff">Time \\ SL%</th>' + sls.map(s => `<th style="padding:2px 3px;font-size:10px">${Math.round(s * 100)}</th>`).join('') + '</tr>';
    const body = cells.map((row, i) => `<tr><td style="position:sticky;left:0;background:#fff;font-size:11px;padding:1px 6px">${minToHHMM(times[i])}</td>` +
      row.map((c, j) => c.days ? `<td title="${minToHHMM(times[i])} · SL ${Math.round(sls[j] * 100)}% · net ${fmt(c.net)} · DD ${fmt(-c.dd)} · ${c.days}d" style="background:${col(c.net)};min-width:14px;height:12px;padding:0"></td>` : '<td style="background:#f3f4f6"></td>').join('') + '</tr>').join('');
    main.innerHTML = `
      <h2 style="margin:4px 0">${mode === 'gridS1' ? 'S1 Time-Based straddle' : 'S2 Sell-Below-Low + Reverse'} — ${mode === 'gridS1' ? 'entry' : 'ref'} time × SL% grid</h2>
      <p style="font-size:12px;color:#6c7a89">${fmtD(p.dateFrom)} → ${fmtD(p.dateTo)} · exit ${p.exitTime} · net of costs · Plateau = average of the 3×3 neighbourhood (prefer high plateau over a single lucky cell). Hover a cell for numbers.</p>
      <div style="overflow:auto;max-height:520px;border:1px solid #e5e7eb;border-radius:8px"><table style="border-collapse:collapse;font-size:10px"><thead>${head}</thead><tbody>${body}</tbody></table></div>
      <div style="display:flex;gap:16px;flex-wrap:wrap">${tbl(byPlat, 'Top 25 by plateau (stable zones)')}${tbl(byNet, 'Top 25 by raw net')}</div>`;
  }
})();
