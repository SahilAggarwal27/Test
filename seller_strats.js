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
          out.push({ side: 'S', et, ep, xt: r.time, xd: r.dt, xp: sl, reason: 'SL', pnl: (ep - sl) * lot });
          if (revMode === 'off') { st = 'done'; break; }
          st = 'long'; ep = sl; et = r.time;
          stop = (revMode === 'candle') ? r.l : refLow;
          if (!(stop < ep)) stop = refLow;
        }
      } else if (st === 'long') {
        if (r.l <= stop) { out.push({ side: 'B', et, ep, xt: r.time, xd: r.dt, xp: stop, reason: 'REV-SL', pnl: (stop - ep) * lot }); st = 'done'; break; }
      } else if (st === 'flat') {
        if (r.l <= refLow) { st = 'short'; ep = refLow; et = r.time; sl = refLow * (1 + slPct); }
      }
    }
    const last = ser[ser.length - 1];
    if (last && st === 'short') out.push({ side: 'S', et, ep, xt: last.time, xd: last.dt, xp: last.p, reason: 'EOD', pnl: (ep - last.p) * lot });
    if (last && st === 'long') out.push({ side: 'B', et, ep, xt: last.time, xd: last.dt, xp: last.p, reason: 'REV-EOD', pnl: (last.p - ep) * lot });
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
        out.push({ side: 'S', et, ep, xt: r.time, xd: r.dt, xp: sl, reason: tag, pnl: (ep - sl) * lot });
        inPos = false;
        if (re < maxRe) { re++; pendingRe = true; } else break;
      }
    }
    const last = ser[ser.length - 1];
    if (inPos) out.push({ side: 'S', et, ep, xt: last.time, xd: last.dt, xp: last.p, reason: 'EOD', pnl: (ep - last.p) * lot });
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
    return { atm, exp, legs: [['CE', ce, ceS], ['PE', pe, peS]] };
  }

  function dateList(p) {
    const f = (p.dateFrom || '').trim(), t = (p.dateTo || '').trim();
    return Object.keys(GROUPED).sort().filter(d => (!f || d >= f) && (!t || d <= t));
  }

  // Next trading day with data (within 6 calendar-sorted dates), from the FULL loaded list.
  SS.nextDate = function (date) {
    const all = Object.keys(GROUPED).sort(), i = all.indexOf(date);
    return (i >= 0 && i + 1 < all.length) ? all[i + 1] : null;
  };
  // Trade window for one leg. Same day: (startM, exitM]. Carry (Next Day): rest of today to 15:30 + next
  // trading day up to the carry exit (same strike + expiry, SL stays live overnight). On the contract's own
  // expiry day there is nothing to carry into -> closes same day at the exit time (flat on expiry day).
  // Returns null when carry is wanted but the next day's data is missing (day skipped, like the page engine).
  SS.window = function (date, inst, strike, exp, side, ser, fromM, inclusive, p) {
    const exitM = parseTime(p.exitTime), closeM = parseTime('15:30');
    const after = r => inclusive ? r.m >= fromM : r.m > fromM;
    const carry = p.carry === 'nextday' && !(exp && exp <= date);
    if (!carry) return ser.filter(r => after(r) && r.m <= exitM).map(r => ({ ...r, dt: date }));
    const nd = SS.nextDate(date); if (!nd) return null;
    const cx = parseTime(p.carryExitTime || p.exitTime);
    const d2 = SS.leg(nd, inst, strike, exp, side).filter(r => r.m <= cx);
    if (!d2.length) return null;
    return ser.filter(r => after(r) && r.m <= closeM).map(r => ({ ...r, dt: date }))
      .concat(d2.map(r => ({ ...r, m: r.m + 1440, dt: nd })));
  };

  function finish(trades, dailyPnl, p) { return { trades, dailyPnl, costs: SS.costOf(trades, p), carrySkips: 0 }; }
  const DOW = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

  SS.runS2 = function (p) {
    const trades = [], dailyPnl = []; let skips = 0;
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
        const win = SS.window(date, inst, strike, L.exp, nm, ser, refM, false, p);
        if (win === null) { skips++; continue; }
        if (!win.length) continue;
        for (const t of SS.s2Leg(win, refLow, p.slPct, p.revMode || 'reflow', lot))
          dt.push({ ...t, date, exitDate: t.xd || date, instrument: inst, leg: nm + (t.side === 'B' ? ' (rev BUY)' : ''), strike });
      }
      if (!dt.length) continue;
      trades.push(...dt);
      dailyPnl.push({ date, dow: DOW[(new Date(date).getDay() + 6) % 7], instrument: inst, atm: L.atm, pnl: dt.reduce((s, t) => s + t.pnl, 0), nTrades: dt.length, slHits: dt.filter(t => t.reason === 'SL').length });
    }
    const res = finish(trades, dailyPnl, p); res.carrySkips = skips; return res;
  };

  SS.runS3 = function (p) {
    const trades = [], dailyPnl = []; let skips = 0;
    const entM = parseTime(p.entryTime), exitM = parseTime(p.exitTime), openM = parseTime('09:15');
    for (const date of dateList(p)) for (const inst of SS.instsFor(date, p)) {
      if (!SPECS[inst]) continue;
      const L = legsFor(date, inst, p, p.entryTime); if (!L) continue;
      const lot = lotFor(inst, date) * p.lots, dt = [];
      for (const [nm, ser, strike] of L.legs) {
        let dh = null;
        for (const r of ser) if (r.m >= openM && r.m <= entM) { if (dh === null || r.h > dh) dh = r.h; }
        const win = SS.window(date, inst, strike, L.exp, nm, ser, entM, true, p);
        if (win === null) { skips++; continue; }
        if (dh === null || win.length < 2 || win[0].m !== entM) continue;
        for (const t of SS.s3Leg(win, dh, p.reSlPct, p.maxReentries, lot))
          dt.push({ ...t, date, exitDate: t.xd || date, instrument: inst, leg: nm, strike });
      }
      if (!dt.length) continue;
      trades.push(...dt);
      dailyPnl.push({ date, dow: DOW[(new Date(date).getDay() + 6) % 7], instrument: inst, atm: L.atm, pnl: dt.reduce((s, t) => s + t.pnl, 0), nTrades: dt.length, slHits: dt.filter(t => /^SL/.test(t.reason)).length });
    }
    const res = finish(trades, dailyPnl, p); res.carrySkips = skips; return res;
  };

  // ---------- grid helpers ----------
  function newCell() { return { net: 0, cum: 0, peak: 0, dd: 0, days: 0, wins: 0, trades: 0 }; }
  function addDay(c, pnl, nTr) { c.net += pnl; c.cum += pnl; if (c.cum > c.peak) c.peak = c.cum; if (c.peak - c.cum > c.dd) c.dd = c.peak - c.cum; c.days++; if (pnl > 0) c.wins++; c.trades += nTr; }
  function rng(a, b, s) { const o = []; for (let x = a; x <= b + 1e-9; x += s) o.push(x); return o; }

  // S1 fast grid: same-day, no re-entry. P&L per leg = SL hit ? ep - SL : ep - exitClose.
  // Uses suffix max of highs after the entry bar, so each (time, SL) cell is O(1) per day/leg.
  SS.gridS1 = function (p, times, sls, wantDaily) {
    const DL = dateList(p), DI = {}; DL.forEach((d, i) => DI[d] = i);
    const cells = times.map(() => sls.map(() => { const c = newCell(); if (wantDaily) c.daily = new Float32Array(DL.length); return c; }));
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
          let ser = [];
          if (exp !== null) {
            const raw = SS.leg(date, inst, strike, exp, side);
            ser = SS.window(date, inst, strike, exp, side, raw, -1, true, p) || [];   // carry-aware (whole day; entry picked below)
          }
          const n = ser.length, suf = new Array(n + 1); suf[n] = -Infinity;
          for (let i = n - 1; i >= 0; i--) suf[i] = Math.max(suf[i + 1], ser[i].h);
          const idx = {}; ser.forEach((r, i) => { if (r.dt === date) idx[r.m] = i; });
          return (prep[k] = { ser, suf, idx });
        };
        for (let ti = 0; ti < times.length; ti++) {
          const tm = times[ti], tstr = minToHHMM(tm);
          const atm = SS.atmAt(date, inst, tstr); if (atm === null) continue;
          const legs = [getLeg(atm + (p.ceOffset || 0) * spec.step, 'CE'), getLeg(atm + (p.peOffset || 0) * spec.step, 'PE')];
          const ok = legs.every(L => L.idx[tm] != null && L.idx[tm] < L.ser.length - 1 && L.ser[L.idx[tm]].dt === date);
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
        if (dayP[ti][si][1]) { addDay(cells[ti][si], dayP[ti][si][0], dayP[ti][si][1]); if (wantDaily) cells[ti][si].daily[DI[date]] = dayP[ti][si][0]; }
    }
    return cells;
  };

  // S2 grid (ref time x SL%): brute force via the S2 engine with cached series.
  SS.gridS2 = async function (p, times, sls, onProg, wantDaily) {
    const DL = dateList(p), DI = {}; DL.forEach((d, i) => DI[d] = i);
    const cells = [];
    for (let ti = 0; ti < times.length; ti++) {
      const row = [];
      for (let si = 0; si < sls.length; si++) {
        const r = SS.runS2({ ...p, refTime: minToHHMM(times[ti]), slPct: sls[si] });
        const c = newCell(); const byDay = {};
        for (const t of r.trades) { const k = t.date; byDay[k] = byDay[k] || [0, 0]; byDay[k][0] += t.pnl - SS.costOf([t], p); byDay[k][1]++; }
        if (wantDaily) c.daily = new Float32Array(DL.length);
        for (const d of Object.keys(byDay).sort()) { addDay(c, byDay[d][0], byDay[d][1]); if (wantDaily && DI[d] != null) c.daily[DI[d]] = byDay[d][0]; }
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
  SS.dateList = dateList;

  // ---------- walk-forward ----------
  // Rolls: pick on the last trainM months, trade the next testM months, roll by testM. Compares:
  //   zoneRoll  = top-N cells by plateau, re-picked every fold (capital split equally -> average of N)
  //   bestRoll  = single best cell by raw train net, re-picked every fold ("switch to whatever worked")
  //   zoneFixed = top-N zone picked on the FIRST train window, never changed
  //   bestFixed = single best from the FIRST train window, never changed
  const addMonths = (d, m) => { const t = new Date(d + 'T00:00:00Z'); t.setUTCMonth(t.getUTCMonth() + m); return t.toISOString().slice(0, 10); };
  SS.walkForward = function (cells, dates, times, sls, o) {
    const nT = times.length, nS = sls.length, lab = (i, j) => minToHHMM(times[i]) + '/' + Math.round(sls[j] * 100) + '%';
    const folds = [], series = { zoneRoll: [], bestRoll: [], zoneFixed: [], bestFixed: [] }, sdates = [];
    let testStart = addMonths(dates[0], o.trainM), fixedZone = null, fixedBest = null;
    while (testStart <= dates[dates.length - 1]) {
      const trainStart = addMonths(testStart, -o.trainM), testEnd = addMonths(testStart, o.testM);
      const tr = [], te = [];
      dates.forEach((d, k) => { if (d >= trainStart && d < testStart) tr.push(k); else if (d >= testStart && d < testEnd) te.push(k); });
      if (tr.length >= 20 && te.length) {
        const net = [];
        for (let i = 0; i < nT; i++) { const row = []; for (let j = 0; j < nS; j++) { let s = 0; const a = cells[i][j].daily; for (const k of tr) s += a[k]; row.push({ net: s }); } net.push(row); }
        const pl = SS.plateau(net), all = [];
        for (let i = 0; i < nT; i++) for (let j = 0; j < nS; j++) all.push({ i, j, net: net[i][j].net, pl: pl[i][j] });
        const zone = [...all].sort((a, b) => b.pl - a.pl).slice(0, o.topN);
        const best = [...all].sort((a, b) => b.net - a.net)[0];
        if (!fixedZone) { fixedZone = zone; fixedBest = best; }
        const avg = (set, k) => set.reduce((s, c) => s + cells[c.i][c.j].daily[k], 0) / set.length;
        const f = { trainStart, testStart, testEnd: dates[te[te.length - 1]], zone: zone.map(c => lab(c.i, c.j)), best: lab(best.i, best.j), pnl: { zoneRoll: 0, bestRoll: 0, zoneFixed: 0, bestFixed: 0 } };
        for (const k of te) {
          const v = { zoneRoll: avg(zone, k), bestRoll: cells[best.i][best.j].daily[k], zoneFixed: avg(fixedZone, k), bestFixed: cells[fixedBest.i][fixedBest.j].daily[k] };
          for (const key in v) { series[key].push(v[key]); f.pnl[key] += v[key]; }
          sdates.push(dates[k]);
        }
        folds.push(f);
      }
      testStart = testEnd;
    }
    const stats = {};
    for (const key in series) {
      let cum = 0, peak = 0, dd = 0; const curve = [];
      for (const v of series[key]) { cum += v; if (cum > peak) peak = cum; dd = Math.max(dd, peak - cum); curve.push(cum); }
      stats[key] = { net: cum, dd, curve, posFolds: folds.filter(f => f.pnl[key] > 0).length };
    }
    return { folds, stats, sdates, fixedZone: fixedZone ? fixedZone.map(c => lab(c.i, c.j)) : [], fixedBest: fixedBest ? lab(fixedBest.i, fixedBest.j) : '' };
  };

  // ---------- portfolio + overlap ----------
  // One line per strategy:  S1 09:23 32 | S2 09:20 31 | S3 09:20 18 Tue | RB 09:20-10:05   (optional: x2 = lots, Mon..Fri = days only)
  const DAYN = { mon: 0, tue: 1, wed: 2, thu: 3, fri: 4 };
  SS.parseLine = function (line) {
    const t = line.trim().split(/\s+/).filter(Boolean); if (!t.length || /^(#|\/\/)/.test(t[0])) return null;
    const kind = t[0].toUpperCase(), o = { kind, name: line.trim(), lots: 1, days: null };
    for (const x of t.slice(1)) {
      const lx = x.toLowerCase();
      if (/^x\d+$/.test(lx)) o.lots = +lx.slice(1);
      else if (lx.slice(0, 3) in DAYN) (o.days = o.days || []).push(DAYN[lx.slice(0, 3)]);
      else if (/^\d{1,2}:\d{2}-\d{1,2}:\d{2}$/.test(x)) { const [a, b] = x.split('-'); o.refStart = a.padStart(5, '0'); o.refEnd = b.padStart(5, '0'); }
      else if (/^\d{1,2}:\d{2}$/.test(x)) o.time = x.padStart(5, '0');
      else if (/^\d+(\.\d+)?%?$/.test(x)) o.pct = parseFloat(x) / 100;
    }
    if (!['S1', 'S2', 'S3', 'RB'].includes(kind)) return { ...o, error: 'unknown type (use S1, S2, S3 or RB)' };
    return o;
  };
  // daily NET pnl by date (costs spread per trade) for one strategy line
  SS.runLine = function (base, o) {
    const p = { ...base, lots: (base.lots || 1) * o.lots };
    if (o.days) { const dm = {}; for (const d of o.days) if (d in base.dayMap) dm[d] = base.dayMap[d]; p.dayMap = dm; p.autoExpiry = false; }
    let r;
    if (o.kind === 'S1') r = runBacktest({ ...p, strategy: 'time_based', entryTime: o.time || p.entryTime, slPct: o.pct != null ? o.pct : p.slPct });
    else if (o.kind === 'S2') r = SS.runS2({ ...p, refTime: o.time || '09:20', slPct: o.pct != null ? o.pct : 0.31 });
    else if (o.kind === 'S3') r = SS.runS3({ ...p, entryTime: o.time || p.entryTime, reSlPct: o.pct != null ? o.pct : 0.18, maxReentries: p.maxReentries || 1 });
    else r = runBacktest({ ...p, strategy: 'breakdown', refStart: o.refStart || '09:20', refEnd: o.refEnd || '10:05', reentryMode: 'original', reentrySL: 'samesl', maxReentries: 50, carry: 'nextday', rbExpMode: 'flat1500' });
    const per = r.trades.length ? (r.costs || 0) / r.trades.length : 0, daily = {};
    for (const d of r.dailyPnl) daily[d.date] = (daily[d.date] || 0) + d.pnl - per * (d.nTrades || 0);
    return daily;
  };
  const ddOf = arr => { let c = 0, pk = 0, dd = 0; const curve = arr.map(v => { c += v; if (c > pk) pk = c; dd = Math.max(dd, pk - c); return c; }); return { net: c, dd, curve }; };
  SS.overlap = function (list) {
    const dates = [...new Set(list.flatMap(x => Object.keys(x.daily)))].sort();
    const M = list.map(x => dates.map(d => x.daily[d] || 0));
    const per = list.map((x, i) => { const s = ddOf(M[i]); const act = M[i].filter(v => v !== 0); return { ...s, name: x.name, days: act.length, wins: act.filter(v => v > 0).length, worst: Math.min(0, ...M[i]) }; });
    const comb = dates.map((d, k) => M.reduce((s, a) => s + a[k], 0));
    const combined = ddOf(comb);
    const n = list.length, both = [], corr = [];
    for (let i = 0; i < n; i++) { both.push([]); corr.push([]); for (let j = 0; j < n; j++) {
      let b = 0, e = 0, sx = 0, sy = 0, sxx = 0, syy = 0, sxy = 0, m = 0;
      for (let k = 0; k < dates.length; k++) { const x = M[i][k], y = M[j][k];
        if (x < 0 && y < 0) b++; if (x < 0 || y < 0) e++;
        if (x !== 0 || y !== 0) { m++; sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y; } }
      both[i].push(e ? b / e : 0);
      const den = Math.sqrt((m * sxx - sx * sx) * (m * syy - sy * sy)); corr[i].push(den ? (m * sxy - sx * sy) / den : 0);
    } }
    const worst = dates.map((d, k) => ({ d, v: comb[k], parts: M.map(a => a[k]) })).sort((a, b) => a.v - b.v).slice(0, 10);
    return { dates, per, combined, both, corr, worst, sumDD: per.reduce((s, x) => s + x.dd, 0), worstSum: per.reduce((s, x) => s + x.worst, 0), worstComb: Math.min(0, ...comb) };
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
    '<option value="gridS2">S2 Sell-Below-Low — grid: ref time × SL%</option>' +
    '<option value="wfS1">S1 — walk-forward: re-pick zone every N months vs never change</option>' +
    '<option value="wfS2">S2 — walk-forward: re-pick zone every N months vs never change</option>' +
    '<option value="portfolio">Portfolio — run several strategies together + overlap check</option>');
  sweepMode.insertAdjacentHTML('afterend', `
    <div id="gridFields" style="display:none;margin-top:6px">
      <div class="time-row"><label style="font-weight:400;font-size:12px;flex:0 0 auto">Time from</label><input type="text" id="gridFrom" value="09:16" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">to</label><input type="text" id="gridTo" value="14:30" style="flex:1"></div>
      <div class="time-row" style="margin-top:4px"><label style="font-weight:400;font-size:12px;flex:0 0 auto">SL% from</label><input type="number" id="gridSlMin" value="15" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">to</label><input type="number" id="gridSlMax" value="60" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">step</label><input type="number" id="gridSlStep" value="1" min="1" style="flex:1"></div>
      <div class="time-row wfOnly" style="margin-top:4px"><label style="font-weight:400;font-size:12px;flex:0 0 auto">Train (months)</label><input type="number" id="wfTrain" value="12" min="1" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">Trade (months)</label><input type="number" id="wfTest" value="3" min="1" style="flex:1">
      <label style="font-weight:400;font-size:12px;flex:0 0 auto">Zone size</label><input type="number" id="wfTop" value="15" min="1" style="flex:1"></div>
      <span style="font-size:11px;color:#6c7a89">Time step = "step min" above. Honors Same Day / Next Day carry. S1 grid: no re-entry. S2 is slower — keep it ~09:16–10:30. Walk-forward needs dates longer than Train + Trade.</span>
    </div>
    <div id="pfFields" style="display:none;margin-top:6px">
      <label style="font-size:12px">One strategy per line (uses dates, costs, lots, Same/Next-Day carry from above)</label>
      <textarea id="pfLines" rows="7" style="width:100%;font-family:monospace;font-size:12px">S1 09:23 32
S1 09:33 23
S2 09:20 31
S3 09:20 18 Tue
RB 09:20-10:05</textarea>
      <span style="font-size:11px;color:#6c7a89">S1 time SL% · S2 ref-time SL% · S3 entry re-entry-SL% · RB window (your live 10:05 rules). Add x2 for 2 lots, Mon/Tue/… to trade only those days.</span>
    </div>`);
  const syncGrid = () => {
    document.getElementById('gridFields').style.display = /^(grid|wf)/.test(sweepMode.value) ? 'block' : 'none';
    document.querySelectorAll('#gridFields .wfOnly').forEach(el => el.style.display = /^wf/.test(sweepMode.value) ? 'flex' : 'none');
    document.getElementById('pfFields').style.display = sweepMode.value === 'portfolio' ? 'block' : 'none';
  };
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
    syncGrid();
  });
  try { const sv = localStorage.getItem('bt_strategy'); if (sv === 'sbl_reverse' || sv === 'dayhigh_straddle') { sel.value = sv; sel.dispatchEvent(new Event('change')); } } catch (e) {}

  function params() {
    const p = buildParams();
    p.refTime = (document.getElementById('s2RefTime').value || '09:20').trim();
    p.refMode = document.getElementById('s2RefMode').value;
    p.revMode = document.getElementById('s2RevMode').value;
    p.reSlPct = parseInt(document.getElementById('s3ReSl').value) / 100;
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

  // intercept Sweep for the portfolio mode
  document.addEventListener('click', async e => {
    if (!e.target.closest || !e.target.closest('#sweepBtn') || sweepMode.value !== 'portfolio') return;
    e.stopPropagation(); e.preventDefault();
    const p = params();
    const lines = document.getElementById('pfLines').value.split('\n').map(SS.parseLine).filter(Boolean);
    const bad = lines.find(o => o.error); if (bad) { status('Line "' + bad.name + '": ' + bad.error); return; }
    if (lines.length < 2) { status('Add at least 2 strategy lines.'); return; }
    status('Loading…');
    await ensureRangeLoaded(p.dateFrom, p.dateTo);
    if (!GROUPED) { status('No data loaded.'); return; }
    const list = [];
    for (let i = 0; i < lines.length; i++) {
      status(`Running ${i + 1}/${lines.length}: ${lines[i].name}…`);
      await new Promise(r => setTimeout(r, 20));
      try { SS.resetCache(); list.push({ name: lines[i].name, daily: SS.runLine(p, lines[i]) }); }
      catch (err) { console.error(err); status('Error in "' + lines[i].name + '": ' + err.message); return; }
    }
    SS.resetCache();
    renderPF(SS.overlap(list), p);
    status(`Portfolio done · ${list.length} strategies`);
  }, true);

  // intercept Sweep for the grid modes
  document.addEventListener('click', async e => {
    if (!e.target.closest || !e.target.closest('#sweepBtn')) return;
    const mode = sweepMode.value;
    if (!/^(grid|wf)/.test(mode)) return;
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
      const wf = /^wf/.test(mode), s1 = /S1$/.test(mode);
      const cells = s1 ? SS.gridS1(p, times, sls, wf)
        : await SS.gridS2(p, times, sls, f => status(`S2 grid… ${Math.round(f * 100)}%`), wf);
      if (wf) {
        const o = { trainM: Math.max(1, +document.getElementById('wfTrain').value || 12), testM: Math.max(1, +document.getElementById('wfTest').value || 3), topN: Math.max(1, +document.getElementById('wfTop').value || 15) };
        renderWF(SS.walkForward(cells, SS.dateList(p), times, sls, o), o, mode, p);
      } else renderGrid(cells, times, sls, mode === 'gridS1' ? 'gridS1' : 'gridS2', p);
      status(`Grid done · ${times.length}×${sls.length} = ${times.length * sls.length} combos · ${((Date.now() - t0) / 1000).toFixed(1)}s`);
    } catch (err) { console.error(err); status('Error: ' + err.message); }
    SS.resetCache();
  }, true);

  function renderPF(r, p) {
    const main = document.getElementById('main'), cap = p.capital || 200000;
    if (!r.dates.length) { main.innerHTML = '<div class="empty"><h2>No trades</h2><p>Check dates / trading days.</p></div>'; return; }
    const pc = v => ' <span style="font-size:11px;opacity:.6">(' + (v / cap * 100).toFixed(1) + '%)</span>';
    const COLS = ['#1F3864', '#e67e22', '#16a085', '#8e44ad', '#c0392b', '#2980b9', '#7f8c8d', '#d35400', '#27ae60', '#f1c40f'];
    const rows = r.per.map((x, i) => `<tr><td><span style="display:inline-block;width:10px;height:10px;background:${COLS[i % COLS.length]};margin-right:6px"></span>${x.name}</td><td class="right ${x.net > 0 ? 'green' : 'red'}">${fmt(x.net)}${pc(x.net)}</td><td class="right red">${x.dd ? fmt(-x.dd) : fmt(0)}</td><td class="right red">${fmt(x.worst)}</td><td class="center">${x.days ? (x.wins / x.days * 100).toFixed(0) : 0}%</td><td class="center">${x.days}</td></tr>`).join('');
    const c = r.combined, saved = r.sumDD - c.dd;
    const shade = v => `rgba(214,39,40,${Math.min(0.85, v * 1.4)})`;
    const short = s => s.length > 18 ? s.slice(0, 18) + '…' : s;
    const mHead = '<tr><th></th>' + r.per.map(x => `<th style="font-size:10px;padding:3px">${short(x.name)}</th>`).join('') + '</tr>';
    const mBody = r.per.map((x, i) => `<tr><td style="font-size:11px;white-space:nowrap">${short(x.name)}</td>` + r.per.map((y, j) => i === j ? '<td style="background:#e5e7eb"></td>'
      : `<td class="center" title="correlation ${r.corr[i][j].toFixed(2)}" style="background:${shade(r.both[i][j])};color:${r.both[i][j] > 0.45 ? '#fff' : '#111'}">${(r.both[i][j] * 100).toFixed(0)}%</td>`).join('') + '</tr>').join('');
    const wRows = r.worst.map(w => `<tr><td>${fmtD(w.d)}</td><td class="right red">${fmt(w.v)}</td>` + w.parts.map(v => `<td class="right ${v < 0 ? 'red' : v > 0 ? 'green' : ''}">${v ? fmt(v) : '—'}</td>`).join('') + '</tr>').join('');
    main.innerHTML = `
      <h2 style="margin:4px 0">Portfolio — ${r.per.length} strategies together</h2>
      <p style="font-size:12px;color:#6c7a89">${fmtD(p.dateFrom)} → ${fmtD(p.dateTo)} · ${p.carry === 'nextday' ? 'Next-Day carry' : 'Same-day'} (RB always as traded live) · net of costs · P&L booked on the entry day</p>
      <div class="dash-grid">
        <div class="card ${c.net >= 0 ? 'pos' : 'neg'}"><div class="t">Combined net</div><div class="v">${fmt(c.net)}</div><div class="sub2">${(c.net / cap * 100).toFixed(1)}% of capital</div></div>
        <div class="card neg"><div class="t">Combined max drawdown</div><div class="v">${fmt(-c.dd)}</div><div class="sub2">vs ${fmt(-r.sumDD)} if all fell together</div></div>
        <div class="card ${saved > 0 ? 'pos' : 'neg'}"><div class="t">Drawdown saved by mixing</div><div class="v">${r.sumDD ? (saved / r.sumDD * 100).toFixed(0) : 0}%</div><div class="sub2">${fmt(saved)}</div></div>
        <div class="card neg"><div class="t">Worst single day</div><div class="v">${fmt(r.worstComb)}</div><div class="sub2">vs ${fmt(r.worstSum)} if every worst day landed together</div></div>
      </div>
      <table><thead><tr><th>Strategy</th><th class="right">Net</th><th class="right">Max DD</th><th class="right">Worst day</th><th class="center">Win%</th><th class="center">Days</th></tr></thead><tbody>${rows}
        <tr style="font-weight:700;background:#eef3f8"><td>Combined</td><td class="right ${c.net > 0 ? 'green' : 'red'}">${fmt(c.net)}${pc(c.net)}</td><td class="right red">${c.dd ? fmt(-c.dd) : fmt(0)}</td><td class="right red">${fmt(r.worstComb)}</td><td></td><td class="center">${r.dates.length}</td></tr></tbody></table>
      <h3 style="margin:14px 0 4px">Overlap — of the days either one lost, % when BOTH lost</h3>
      <p style="font-size:12px;color:#6c7a89">Low (light) = they protect each other. High (dark red) = basically the same bet, adds risk. Hover a cell for correlation of daily P&L.</p>
      <div style="overflow:auto"><table style="width:auto">${mHead}${mBody}</table></div>
      <div class="chart-wrap" style="height:320px;margin-top:12px"><canvas id="pfChart"></canvas></div>
      <h3 style="margin:14px 0 4px">10 worst combined days</h3>
      <div style="overflow:auto"><table><thead><tr><th>Date</th><th class="right">Combined</th>${r.per.map(x => `<th class="right" style="font-size:10px">${short(x.name)}</th>`).join('')}</tr></thead><tbody>${wRows}</tbody></table></div>`;
    if (window._pfChart) window._pfChart.destroy();
    window._pfChart = new Chart(document.getElementById('pfChart').getContext('2d'), {
      type: 'line',
      data: { labels: r.dates.map(fmtD), datasets: [{ label: 'Combined', data: c.curve, borderColor: '#111', borderWidth: 3, pointRadius: 0 }]
        .concat(r.per.map((x, i) => ({ label: x.name, data: x.curve, borderColor: COLS[i % COLS.length], borderWidth: 1.5, pointRadius: 0 }))) },
      options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { title: { display: true, text: 'Equity — each strategy vs combined (₹)' } } }
    });
  }

  function renderWF(r, o, mode, p) {
    const main = document.getElementById('main');
    if (!r.folds.length) { main.innerHTML = `<div class="empty"><h2>Not enough history</h2><p>Pick a date range longer than ${o.trainM} + ${o.testM} months.</p></div>`; return; }
    const NAMES = { zoneRoll: `Zone of ${o.topN}, re-picked every ${o.testM}M`, bestRoll: `Single best, switched every ${o.testM}M (chasing)`, zoneFixed: `Zone of ${o.topN} from first ${o.trainM}M, never changed`, bestFixed: 'Single best from first window, never changed' };
    const COL = { zoneRoll: '#1a9850', bestRoll: '#d62728', zoneFixed: '#1f3a5f', bestFixed: '#f39c12' };
    const keys = Object.keys(NAMES).sort((a, b) => r.stats[b].net - r.stats[a].net);
    const rows = keys.map((k, n) => { const s = r.stats[k]; return `<tr${n === 0 ? ' style="background:#eaf8ee;font-weight:600"' : ''}><td><span style="display:inline-block;width:10px;height:10px;background:${COL[k]};margin-right:6px"></span>${NAMES[k]}</td><td class="right ${s.net > 0 ? 'green' : 'red'}">${fmt(s.net)}</td><td class="right red">${s.dd ? fmt(-s.dd) : fmt(0)}</td><td class="center">${s.dd > 0 ? (s.net / s.dd).toFixed(2) : '∞'}</td><td class="center">${s.posFolds}/${r.folds.length}</td></tr>`; }).join('');
    const frows = r.folds.map(f => `<tr><td>${fmtD(f.testStart)} → ${fmtD(f.testEnd)}</td><td style="font-size:11px">${f.zone.slice(0, 6).join(', ')}${f.zone.length > 6 ? ' …' : ''}</td><td>${f.best}</td>` +
      ['zoneRoll', 'bestRoll', 'zoneFixed', 'bestFixed'].map(k => `<td class="right ${f.pnl[k] > 0 ? 'green' : 'red'}">${fmt(f.pnl[k])}</td>`).join('') + '</tr>').join('');
    main.innerHTML = `
      <h2 style="margin:4px 0">${/S1$/.test(mode) ? 'S1 Time-Based' : 'S2 Sell-Below-Low'} — walk-forward (train ${o.trainM}M → trade ${o.testM}M, rolling)</h2>
      <p style="font-size:12px;color:#6c7a89">Only out-of-sample days are counted (each period is traded with settings chosen on the months BEFORE it). ${p.carry === 'nextday' ? 'Next-Day carry' : 'Same-day'} · net of costs · 1 lot total (zones split it equally). First zone: ${r.fixedZone.slice(0, 8).join(', ')}${r.fixedZone.length > 8 ? ' …' : ''}</p>
      <table><thead><tr><th>Approach</th><th class="right">Net (out-of-sample)</th><th class="right">Max DD</th><th class="center">Net/DD</th><th class="center">Profitable periods</th></tr></thead><tbody>${rows}</tbody></table>
      <div class="chart-wrap" style="height:320px;margin-top:12px"><canvas id="wfChart"></canvas></div>
      <h3 style="margin:12px 0 6px">Each period</h3>
      <div style="overflow:auto;max-height:420px"><table><thead><tr><th>Traded period</th><th>Zone picked (first 6)</th><th>Single best</th><th class="right">Zone re-pick</th><th class="right">Best switch</th><th class="right">Zone fixed</th><th class="right">Best fixed</th></tr></thead><tbody>${frows}</tbody></table></div>`;
    if (window._wfChart) window._wfChart.destroy();
    window._wfChart = new Chart(document.getElementById('wfChart').getContext('2d'), {
      type: 'line',
      data: { labels: r.sdates.map(fmtD), datasets: Object.keys(NAMES).map(k => ({ label: NAMES[k], data: r.stats[k].curve, borderColor: COL[k], backgroundColor: COL[k], pointRadius: 0, borderWidth: 2 })) },
      options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { title: { display: true, text: 'Out-of-sample equity (₹)' } } }
    });
  }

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
