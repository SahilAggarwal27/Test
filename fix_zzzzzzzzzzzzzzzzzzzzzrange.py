#!/usr/bin/env python3
# Date-range buttons (1M..3Y, Max): count back from the To date over the SERVER's full history,
# not just the few months already loaded in the browser (the range is fetched when you press Run).
import io, os, sys
P = os.environ.get("BT_HTML", "backtester.html")
if not os.path.exists(P): print("backtester.html not found"); sys.exit(1)
h = io.open(P, encoding="utf-8").read()
A, B = "<script>/*RANGEBTN*/", "/*RANGEBTN-END*/</script>"
JS = r"""
(function(){
  if (typeof document === 'undefined' || typeof MutationObserver === 'undefined') return;
  let first = null;   // earliest date the server has
  fetch(location.origin + '/coverage', { cache: 'no-store' }).then(r => r.ok ? r.text() : '').then(t => {
    const ds = (t.match(/\d{4}-\d{2}-\d{2}/g) || []).sort(); if (ds.length) first = ds[0];
  }).catch(() => {});
  const fd = $('dateFrom'), td = $('dateTo');
  document.addEventListener('click', e => {          // capture phase: runs before (and replaces) the old handler
    const b = e.target.closest && e.target.closest('.range-btns button'); if (!b) return;
    e.stopPropagation();
    const months = parseInt(b.dataset.months);
    const to = td.value || new Date().toISOString().slice(0, 10);
    let from;
    if (months === 0) from = first || (() => { const d = new Date(to + 'T00:00:00Z'); d.setUTCFullYear(d.getUTCFullYear() - 10); return d.toISOString().slice(0, 10); })();
    else { const d = new Date(to + 'T00:00:00Z'); d.setUTCMonth(d.getUTCMonth() - months); from = d.toISOString().slice(0, 10); if (first && from < first) from = first; }
    fd.value = from; td.value = to;
    document.querySelectorAll('.range-btns button').forEach(x => { x.style.background = ''; x.style.color = ''; });
    b.style.background = '#1F3864'; b.style.color = '#fff';
  }, true);
  [fd, td].forEach(el => el && el.addEventListener('change', () => document.querySelectorAll('.range-btns button').forEach(x => { x.style.background = ''; x.style.color = ''; })));
})();
"""
block = A + JS + B + "\n"
if A in h and B in h:
    i = h.index(A); j = h.index(B) + len(B)
    if h[j:j+1] == "\n": j += 1
    h = h[:i] + block + h[j:]
else:
    k = h.rfind("</body>")
    if k < 0: print("no </body> - skipped"); sys.exit(0)
    h = h[:k] + block + h[k:]
io.open(P, "w", encoding="utf-8").write(h)
print("date-range buttons use full server history")
