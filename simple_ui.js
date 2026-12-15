/* ================= SIMPLE UI: presets, "What do you want to do?", plain names + explanations, Advanced box =================
   Layout only: re-uses the page's existing controls, buttons and engines (no logic copied). Runs after seller_strats.js. */
(function () {
  if (typeof document === 'undefined') return;
  const $ = id => document.getElementById(id);
  const sel = $('strategy'), sweepMode = $('sweepMode'), runBtn = $('runBtn'), sweepBtn = $('sweepBtn');
  if (!sel || !sweepMode || !runBtn || !sweepBtn || sel.__simpleUI) return;
  sel.__simpleUI = true;
  const show = (el, on, disp) => { if (el) el.style.display = on ? (disp || '') : 'none'; };
  const fire = (el, ev) => el && el.dispatchEvent(new Event(ev || 'change', { bubbles: true }));

  // ---------- 1. plain names + one-line explanations ----------
  const S = {
    time_based: ['Timed Straddle', 'Sell ATM CE + PE at a set time. Each leg has its own SL %. Exit at a set time, or carry overnight. (His 9:23 / 32%.)'],
    breakdown: ['Range Breakout (my live)', 'Note the 09:20–10:05 low. Sell a leg when it breaks below that low; SL = the window high. Your live strategy.'],
    cross_expiry: ['Cross Expiry', 'On expiry day at 2 PM, move the open side into the next expiry of the other index.'],
    sbl_reverse: ['Sell Below Low + Reverse', "Note each leg's 9:20 low and sell when it breaks below. On SL, buy the same option, with its stop at that low."],
    dayhigh_straddle: ['Day-High Straddle (Tuesday)', "Sell ATM CE + PE. First SL = that leg's high so far today. If hit, re-sell with an 18% SL. For expiry day."]
  };
  for (const o of sel.options) if (S[o.value]) o.textContent = S[o.value][0];
  const HELP = 'font-size:12px;color:#3b4a5a;background:#eef3fb;border:1px solid #cdddf3;border-radius:6px;padding:7px 9px;margin:6px 0 4px';
  sel.insertAdjacentHTML('afterend', `<div id="suStratHelp" style="${HELP}"></div>
    <label id="suTueWrap" style="display:none;font-weight:400;font-size:13px;margin-top:4px"><input type="checkbox" id="suTueOnly" checked> Tuesday only (NIFTY expiry day)</label>`);

  // ---------- 2. presets + task picker, placed above the Strategy dropdown ----------
  const stratLabel = sel.previousElementSibling && sel.previousElementSibling.tagName === 'LABEL' ? sel.previousElementSibling : sel;
  const BTN = 'flex:1 1 45%;padding:7px 6px;font-size:12px;border:1px solid #c9d6e8;background:#fff;color:#1f3a5f;border-radius:6px;cursor:pointer;margin:0';
  stratLabel.insertAdjacentHTML('beforebegin', `
    <div id="suPresetWrap">
      <label>Quick start</label>
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px">
        <button type="button" class="suPreset" data-p="s923" style="${BTN}">His 9:23 / 32%</button>
        <button type="button" class="suPreset" data-p="sbl" style="${BTN}">His sell-below-low</button>
        <button type="button" class="suPreset" data-p="tue" style="${BTN}">His Tuesday straddle</button>
        <button type="button" class="suPreset" data-p="live" style="${BTN}">My live 10:05</button>
      </div>
    </div>
    <label>What do you want to do?</label>
    <select id="suTask">
      <option value="once">Run once</option>
      <option value="grid">Find best time &amp; SL</option>
      <option value="wf">Does changing help?</option>
      <option value="portfolio">Run together (portfolio)</option>
    </select>
    <div id="suTaskHelp" style="${HELP}"></div>`);
  const task = $('suTask');
  const TASKHELP = {
    once: 'Test one setting over your dates.',
    grid: 'Heatmap of every entry time × SL %, with the most stable zones ranked.',
    wf: 'Compares re-picking settings every few months with never changing — on months the settings never saw.',
    portfolio: 'Several strategies together: combined profit and drawdown, and whether they lose on the same days.'
  };

  // ---------- 3. Advanced box (moves existing controls; ids and handlers unchanged) ----------
  const adv = document.createElement('details');
  adv.id = 'suAdvanced';
  adv.style.cssText = 'margin:12px 0 10px;border:1px solid #e5e7eb;border-radius:8px;padding:6px 10px;background:#fafbfc';
  adv.innerHTML = '<summary style="cursor:pointer;font-weight:700;color:#1f3a5f">Advanced settings <span style="font-weight:400;font-size:11px;color:#6c7a89">(expiry, strikes, re-entry, costs, lots, capital, trading days)</span></summary>';
  runBtn.parentNode.insertBefore(adv, runBtn);
  const put = el => { if (el) adv.appendChild(el); };
  const withLabel = el => { if (!el) return; const lb = el.previousElementSibling; if (lb && lb.tagName === 'LABEL') put(lb); put(el); };
  ['expiryType', 'ceOffset', 'peOffset'].forEach(id => withLabel($(id)));
  const strikeNote = [...document.querySelectorAll('p')].find(p => /ATM is auto-picked from spot/.test(p.textContent)); put(strikeNote);
  ['reentryMode', 'reentrySL', 'maxReentries'].forEach(id => withLabel($(id)));
  const h3 = t => [...document.querySelectorAll('h3')].find(h => h.textContent.indexOf(t) >= 0);
  const costs = h3('Costs');
  if (costs) { put(costs); ['brokerage', 'slippage', 'lots', 'capital'].forEach(id => withLabel($(id))); }
  const days = h3('Trading Days');
  if (days) {
    put(days); put(document.querySelector('.day-grid'));
    for (const id of ['autoExpiry', 'tradeAll']) {
      const lb = $(id) && $(id).closest('label'); if (!lb) continue;
      const sp = lb.nextElementSibling; put(lb); if (sp && sp.tagName === 'SPAN') put(sp);
    }
  }

  // ---------- 4. the old Sweep section becomes part of the task flow ----------
  const swH3 = h3('Sweep');
  const swHelp = swH3 && swH3.nextElementSibling && swH3.nextElementSibling.tagName === 'SPAN' ? swH3.nextElementSibling : null;
  const endRow = $('sweepUntil') && $('sweepUntil').closest('.time-row');
  const endHint = endRow && endRow.nextElementSibling && endRow.nextElementSibling.tagName === 'SPAN' ? endRow.nextElementSibling : null;
  [swH3, swHelp, endHint].forEach(el => show(el, false));
  const gf = $('gridFields');
  if (gf && !$('suGridStep')) {
    const row = gf.querySelector('.time-row');
    if (row) row.insertAdjacentHTML('beforeend', '<label style="font-weight:400;font-size:12px;flex:0 0 auto">step</label><input type="number" id="suGridStep" value="1" min="1" max="30" style="flex:1">');
    const gs = $('suGridStep'); if (gs) gs.addEventListener('input', () => { $('sweepStep').value = gs.value; });
    const hint = gf.querySelector(':scope > span'); if (hint) hint.textContent = 'Uses your Same Day / Next Day setting. Bigger steps run faster. Sell Below Low is slower — keep it to about 09:16–10:30.';
  }
  sweepMode.insertAdjacentHTML('beforebegin', '<div id="suNA" style="display:none;font-size:12px;color:#8a5a00;background:#fff6e5;border:1px solid #f3d9a4;border-radius:6px;padding:7px 9px;margin:6px 0"></div>');
  const na = $('suNA');
  const btnText = sweepBtn.textContent;
  const cmpBtn = $('cmpBtn');

  function apply() {
    const t = task.value, st = sel.value;
    const s1 = st === 'time_based', s2 = st === 'sbl_reverse', rbce = st === 'breakdown' || st === 'cross_expiry';
    $('suTaskHelp').textContent = TASKHELP[t];
    $('suStratHelp').textContent = S[st] ? S[st][1] : '';
    show($('suTueWrap'), st === 'dayhigh_straddle' && t === 'once', 'block');
    const pf = t === 'portfolio';
    [$('suPresetWrap'), stratLabel, sel, $('suStratHelp')].forEach(el => show(el, !pf));
    let mode = null, msg = '';
    if (t === 'grid') mode = s1 ? 'gridS1' : s2 ? 'gridS2' : st === 'breakdown' ? 'rbwin' : st === 'cross_expiry' ? 'ce' : null;
    if (t === 'wf') mode = s1 ? 'wfS1' : s2 ? 'wfS2' : null;
    if (pf) mode = 'portfolio';
    if (t !== 'once' && !mode) msg = (t === 'grid' ? '"Find best time & SL"' : '"Does changing help?"') + ' works with Timed Straddle and Sell Below Low' + (t === 'grid' ? ', Range Breakout and Cross Expiry' : '') + '. Pick one of those, or use "Run once".';
    if (mode === 'gridS1' || mode === 'gridS2' || mode === 'wfS1' || mode === 'wfS2' || mode === 'portfolio') { sweepMode.value = mode; fire(sweepMode); }
    else if (mode === 'rbwin') { sweepMode.value = 'roll'; fire(sweepMode); }
    else if (mode === 'ce') { if (sweepMode.value !== 'roll' && sweepMode.value !== 'morning') sweepMode.value = 'roll'; fire(sweepMode); }
    for (const o of sweepMode.options) o.hidden = !(o.value === 'roll' || o.value === 'morning');
    show(sweepMode, mode === 'ce', 'block');
    show(endRow, mode === 'rbwin' || mode === 'ce', 'flex');
    if (endRow) { const lb = endRow.querySelector('label'); if (lb) lb.textContent = mode === 'rbwin' ? 'Window END up to' : 'END up to'; }
    if (gf) show(gf, /^(gridS|wfS)/.test(mode || ''), 'block');
    show($('pfFields'), pf, 'block');
    show(na, !!msg, 'block'); na.textContent = msg;
    show(runBtn, t === 'once', 'block'); show(cmpBtn, t === 'once', 'block');
    show(sweepBtn, t !== 'once' && !!mode, 'block');
    sweepBtn.textContent = t === 'once' ? btnText : '▶ Run';
    try { localStorage.setItem('bt_suTask', t); } catch (e) {}
  }
  task.addEventListener('change', apply);
  sel.addEventListener('change', () => setTimeout(apply, 0));
  try { const v = localStorage.getItem('bt_suTask'); if (v && TASKHELP[v]) task.value = v; } catch (e) {}

  // ---------- 5. "Tuesday only" for the Day-High Straddle (Run once) ----------
  if (typeof buildParams === 'function') {
    const _bp = buildParams;
    buildParams = function () {
      const p = _bp.apply(this, arguments);
      p.suTueOnly = sel.value === 'dayhigh_straddle' && task.value === 'once' && $('suTueOnly') && $('suTueOnly').checked;
      return p;
    };
  }
  const SS = window.SellerStrats;
  if (SS && SS.runS3) {
    const _r3 = SS.runS3;
    SS.runS3 = function (p) {
      if (p && p.suTueOnly) p = { ...p, dayMap: { 1: (p.dayMap && p.dayMap[1]) || 'NIFTY' }, autoExpiry: false, tradeAll: false };
      return _r3.call(this, p);
    };
  }

  // ---------- 6. presets ----------
  const setV = (id, v, ev) => { const el = $(id); if (el) { el.value = v; if (ev) fire(el, ev); } };
  const setSL = v => { setV('slPct', v); if ($('slLabel')) $('slLabel').textContent = v; };
  const setTime = (h, m, id) => { setV(id + 'Hour', h); setV(id + 'Min', m); };
  const carry = v => { const r = document.querySelector('input[name=carry][value=' + v + ']'); if (r) { r.checked = true; fire(r); } };
  const PRE = {
    s923: () => { setV('strategy', 'time_based', 'change'); setTime('09', '23', 'entry'); setSL(32); setV('reentryMode', 'none'); setV('maxReentries', 0); carry('nextday'); },
    sbl: () => { setV('strategy', 'sbl_reverse', 'change'); setV('s2RefTime', '09:20'); setV('s2RefMode', 'candle'); setV('s2RevMode', 'reflow'); setTimeout(() => setSL(31), 0); },
    tue: () => { setV('strategy', 'dayhigh_straddle', 'change'); setTime('09', '20', 'entry'); setV('s3ReSl', 18); if ($('s3ReSlLabel')) $('s3ReSlLabel').textContent = '18'; setTimeout(() => setV('maxReentries', 1), 0); if ($('suTueOnly')) $('suTueOnly').checked = true; },
    live: () => { setV('strategy', 'breakdown', 'change'); setTimeout(() => { if ($('scenario') && [...$('scenario').options].some(o => o.value === 'rb:flat1500')) setV('scenario', 'rb:flat1500', 'change'); }, 0); setV('refStart', '09:20'); setV('refEnd', '10:05'); carry('nextday'); }
  };
  document.querySelectorAll('.suPreset').forEach(b => b.addEventListener('click', () => {
    task.value = 'once';
    PRE[b.dataset.p]();
    document.querySelectorAll('.suPreset').forEach(x => { x.style.background = '#fff'; x.style.color = '#1f3a5f'; });
    b.style.background = '#1f3a5f'; b.style.color = '#fff';
    setTimeout(() => { apply(); const s = $('status'); if (s) s.textContent = 'Preset loaded: ' + b.textContent + ' — pick your dates and press Run.'; }, 30);
  }));

  apply();
})();
