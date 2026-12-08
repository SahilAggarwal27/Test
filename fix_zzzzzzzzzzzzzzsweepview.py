#!/usr/bin/env python3
# Simpler Range Breakout sweep view:
#  - 3 cards: best entry time, your current time (refEnd box, e.g. 10:03) with its rank, worst time
#  - one tall bar chart of Net P&L by entry time (in time order); top 3 = dark green, current time = blue
#  - table below unchanged (ranked)
import io, os, sys, shutil
P = os.environ.get("BT_HTML", "backtester.html")
s = io.open(P, encoding="utf-8").read()
if "/*SWEEPVIEW*/" in s:
    print("Already fixed."); sys.exit(0)
A = "</body>"
if s.count(A) != 1:
    print("ABORT: anchor count %d != 1" % s.count(A)); sys.exit(1)
JS = r"""
/*SWEEPVIEW*/
renderSweep = function(results, base){
  const main = $('main');
  if (!results.length){ main.innerHTML='<div class="empty"><h2>No sweep results</h2><p>Check the date range has Range-Breakout data.</p></div>'; return; }
  const cur = (($('refEnd') || {}).value || '10:03').trim();
  const best = results[0], worst = results[results.length-1];
  const ci = results.findIndex(r => r.refEnd === cur), c = ci >= 0 ? results[ci] : null;
  const top3 = results.slice(0, 3).map(r => r.refEnd);
  const K = v => (v >= 0 ? '' : '−') + '₹' + Math.round(Math.abs(v) / 1000) + 'k';
  const rows = results.map((r,i)=>`<tr${i===0?' style="background:#eaf8ee;font-weight:600"':(r.refEnd===cur?' style="background:#eaf1fb;font-weight:600"':'')}>
    <td>${i+1}</td><td>${r.refEnd}</td>
    <td class="right ${r.net>0?'green':'red'}">${fmt(r.net)}</td>
    <td class="center">${r.winPct.toFixed(0)}%</td>
    <td class="center">${r.days}</td><td class="center">${r.trades}</td></tr>`).join('');
  main.innerHTML = `
    <div class="dash-grid" style="grid-template-columns:repeat(3,1fr)">
      <div class="card pos"><div class="t">Best entry time</div><div class="v">${best.refEnd}</div><div class="sub2">${fmt(best.net)} · win ${best.winPct.toFixed(0)}%</div></div>
      <div class="card"><div class="t">Your time (${cur})</div><div class="v">${c ? fmt(c.net) : 'not tested'}</div><div class="sub2">${c ? 'rank ' + (ci+1) + ' of ' + results.length + ' · ' + (best.net - c.net > 0 ? K(best.net - c.net) + ' less than best' : 'best') : 'set END up to / step so it is included'}</div></div>
      <div class="card neg"><div class="t">Worst entry time</div><div class="v">${worst.refEnd}</div><div class="sub2">${fmt(worst.net)}</div></div>
    </div>
    <div style="font-size:12px;color:#6c7a89;margin:4px 0 6px">Entry = sell after the ${base.refStart}–END range breaks. Dark green = top 3, blue = your current time.</div>
    <div class="chart-wrap" style="height:320px"><canvas id="sweepChart"></canvas></div>
    <table><thead><tr><th>#</th><th>Entry time</th><th class="right">Net P&L</th><th class="center">Win%</th><th class="center">Days</th><th class="center">Trades</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
  const chrono = [...results].sort((a,b)=>parseTime(a.refEnd)-parseTime(b.refEnd));
  const col = r => r.refEnd === cur ? '#1F6FD1' : top3.includes(r.refEnd) ? '#13702B' : (r.net > 0 ? '#8FD19E' : '#E8A0A0');
  if (window._sweepChart) window._sweepChart.destroy();
  window._sweepChart = new Chart($('sweepChart').getContext('2d'), {
    type:'bar',
    data:{ labels: chrono.map(r=>r.refEnd), datasets:[{label:'Net P&L', data: chrono.map(r=>r.net), backgroundColor: chrono.map(col)}]},
    options:{responsive:true, maintainAspectRatio:false, animation:false,
      plugins:{title:{display:true,text:'Net P&L by entry time'}, legend:{display:false},
        tooltip:{callbacks:{label: x => fmt(x.parsed.y)}}},
      scales:{y:{ticks:{callback: v => K(v)}}, x:{ticks:{autoSkip:true, maxRotation:0}}}}
  });
};
"""
s = s.replace(A, "<script>" + JS + "</script>\n" + A)
shutil.copyfile(P, P + ".baksweepview")
io.open(P, "w", encoding="utf-8").write(s)
print("Sweep view simplified.")
