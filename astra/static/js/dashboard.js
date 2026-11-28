// Mission Control: draws the sky, arrivals timeline and organization bars from /api/summary,
// and refreshes every 8 seconds so check-ins appear live.
(function () {
  var dash = document.getElementById('dash');
  if (!dash) return;
  var NS = 'http://www.w3.org/2000/svg';
  var LABEL = { CHECKED_IN: 'Checked in', DUPLICATE: 'Already checked in', REVOKED: 'Revoked ticket', INVALID: 'Not a valid ticket',
    WRONG_EVENT: 'Wrong event', CANCELLED: 'Cancelled registration', UNDONE: 'Check-in undone' };
  var CIRC = 427.3;
  var last = {};

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function sv(tag, attrs, parent) { var n = document.createElementNS(NS, tag); for (var k in attrs) n.setAttribute(k, attrs[k]); if (parent) parent.appendChild(n); return n; }
  function changed(key, value) { var s = JSON.stringify(value); if (last[key] === s) return false; last[key] = s; return true; }

  function stats(s) {
    document.querySelectorAll('[data-stat]').forEach(function (n) { n.textContent = s[n.dataset.stat]; });
    document.getElementById('pct').textContent = Math.round(s.percent) + '%';
    document.getElementById('dial-fill').setAttribute('stroke-dashoffset', (CIRC * (1 - s.percent / 100)).toFixed(1));
    document.getElementById('inv-row').hidden = !s.invalid;
    document.getElementById('sky-empty').hidden = !!(s.total || s.invalid);
  }

  var skyObserved = false;
  function sky(rows) {
    AstraSky.render(document.getElementById('admin-sky'), {
      rows: rows,
      link: function (id) { return dash.dataset.attendeeUrl + '/' + id; }
    });
    if (!skyObserved) { skyObserved = true; AstraSkyObserve(document.getElementById('admin-sky')); }
  }

  function hhmm(ms) { return new Date(ms).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); }

  function timeline(iso) {
    var host = document.getElementById('timeline'), empty = document.getElementById('tl-empty'), note = document.getElementById('tl-note');
    host.textContent = '';
    if (!iso.length) { empty.hidden = false; note.textContent = ''; return; }
    empty.hidden = true;
    var ts = iso.map(function (t) { return new Date(t).getTime(); });
    var min = Math.min.apply(null, ts), max = Math.max.apply(null, ts);
    var STEP = (max - min) > 12 * 3600000 ? 3600000 : 600000;
    var start = Math.floor(min / STEP) * STEP, end = Math.max(Math.floor(max / STEP) * STEP, start + 5 * STEP);
    var n = Math.round((end - start) / STEP) + 1, counts = [], i;
    for (i = 0; i < n; i++) counts.push(0);
    ts.forEach(function (t) { counts[Math.floor((t - start) / STEP)]++; });
    var peak = Math.max.apply(null, counts), total = ts.length;
    var top = Math.max(4, Math.ceil(peak / 2) * 2);
    var W = 640, H = 230, L = 30, R = 12, T = 16, B = 30, pw = W - L - R, ph = H - T - B, bw = pw / n;
    var svg = sv('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'class': 'tl-svg', 'aria-label': total + ' arrivals; busiest period had ' + peak }, host);
    [0, 0.5, 1].forEach(function (f) {
      var y = T + ph * (1 - f);
      sv('line', { x1: L, x2: W - R, y1: y, y2: y, 'class': 'grid' }, svg);
      sv('text', { x: L - 8, y: y + 4, 'class': 'axis', 'text-anchor': 'end' }, svg).textContent = Math.round(top * f);
    });
    counts.forEach(function (c, k) {
      if (!c) return;
      var h = ph * c / top;
      sv('rect', { x: L + k * bw + bw * 0.14, y: T + ph - h, width: Math.max(2, bw * 0.72), height: h, rx: 1.5, 'class': 'bar' }, svg);
    });
    var run = 0, pts = counts.map(function (c, k) { run += c; return (L + k * bw + bw / 2).toFixed(1) + ',' + (T + ph * (1 - run / total)).toFixed(1); });
    sv('polyline', { points: pts.join(' '), 'class': 'cum' }, svg);
    var every = Math.max(1, Math.ceil(n / 6));
    for (i = 0; i < n; i += every) sv('text', { x: L + i * bw + bw / 2, y: H - 8, 'class': 'axis', 'text-anchor': 'middle' }, svg).textContent = hhmm(start + i * STEP);
    var pk = counts.indexOf(peak);
    note.textContent = 'Busiest ' + (STEP === 600000 ? '10 minutes' : 'hour') + ': ' + peak + ' arrival' + (peak === 1 ? '' : 's') + ' at ' + hhmm(start + pk * STEP);
  }

  function orgs(list) {
    var ul = document.getElementById('orgs'); ul.textContent = '';
    document.getElementById('orgs-empty').hidden = !!list.length;
    var max = Math.max.apply(null, [1].concat(list.map(function (o) { return o.total; })));
    list.forEach(function (o) {
      var li = el('li', 'org');
      var head = el('div', 'org-head'); head.appendChild(el('span', 'org-name', o.name)); head.appendChild(el('span', 'org-count', o.arrived + ' of ' + o.total));
      var bar = el('div', 'org-bar'); bar.setAttribute('aria-hidden', 'true');
      var all = el('span', 'org-all'); all.style.width = (o.total / max * 100) + '%';
      var got = el('span', 'org-got'); got.style.width = (o.arrived / o.total * 100) + '%';
      all.appendChild(got); bar.appendChild(all);
      li.appendChild(head); li.appendChild(bar); ul.appendChild(li);
    });
  }

  function activity(list) {
    var ul = document.getElementById('activity'); ul.textContent = '';
    if (!list.length) { ul.appendChild(el('li', 'empty', 'No scans yet. Check-ins will appear here as they happen.')); return; }
    list.forEach(function (r) {
      var li = el('li', 'act act-' + r.result.toLowerCase());
      li.appendChild(el('span', 'act-icon'));
      var main = el('span', 'act-main');
      main.appendChild(el('strong', null, r.full_name || 'Unrecognized code'));
      main.appendChild(el('span', 'muted', r.organization || r.star_id || 'No match found'));
      li.appendChild(main);
      li.appendChild(el('span', 'act-result', LABEL[r.result] || r.result));
      var t = el('span', 'act-time'), tm = el('time', null, r.scanned_at);
      tm.setAttribute('datetime', r.scanned_at); tm.setAttribute('data-local', ''); t.appendChild(tm);
      li.appendChild(t); ul.appendChild(li);
    });
    window.AstraLocalise(ul);
  }

  function render(d) {
    stats(d.stats);
    if (changed('sky', d.sky)) sky(d.sky);
    if (changed('arr', d.arrivals)) timeline(d.arrivals);
    if (changed('orgs', d.orgs)) orgs(d.orgs);
    if (changed('act', d.activity)) activity(d.activity);
  }

  function tick() {
    if (document.hidden) return;
    fetch(dash.dataset.url, { credentials: 'same-origin' })
      .then(function (r) { if (r.status === 401) { location.reload(); return null; } return r.json(); })
      .then(function (d) { if (d) render(d); })
      .catch(function () {});
  }
  tick();
  setInterval(tick, 8000);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) tick(); });
})();
