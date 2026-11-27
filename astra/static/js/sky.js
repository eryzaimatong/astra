// ASTRA star chart. Every registrant is a star; stars are grouped into constellations of six
// in registration order. Positions are deterministic (seeded), so a star never moves once placed.
(function () {
  var NS = 'http://www.w3.org/2000/svg';
  var PER = 6;                         // attendees per constellation
  var GOLDEN = 2.399963229728653;
  var W = 1200, H = 800;               // base chart size
  var ORIGIN_X = 0.62;                 // chart centre sits right of centre so headline copy has room

  function rng(seed) {
    var a = seed >>> 0;
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function svg(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  // Layout: constellation centres follow a Fermat spiral; members form a short random-walk chain.
  function layout(count) {
    var shown = Math.max(count, 1);
    var groups = Math.ceil(shown / PER);
    var stars = [], lines = [];
    for (var k = 0; k < groups; k++) {
      var r = 118 * Math.sqrt(k + 0.55), th = k * GOLDEN + 0.4;
      var ox = r * Math.cos(th) * 1.55, oy = r * Math.sin(th) * 1.02;
      var R = rng(k * 7919 + 101), heading = R() * 6.283, pts = [[0, 0]], x = 0, y = 0, mx = 0, my = 0, m;
      for (m = 1; m < PER; m++) {
        heading += (R() < 0.5 ? -1 : 1) * (0.7 + R() * 1.0);
        var step = 28 + R() * 32;
        x += Math.cos(heading) * step; y += Math.sin(heading) * step;
        pts.push([x, y]);
      }
      pts.forEach(function (p) { mx += p[0] / PER; my += p[1] / PER; });
      var inGroup = count === 0 ? PER : Math.min(PER, count - k * PER);
      var branch = R() < 0.75;
      for (m = 0; m < inGroup; m++) {
        stars.push({ x: ox + pts[m][0] - mx, y: oy + pts[m][1] - my, mag: 0.55 + R() * 0.9, i: k * PER + m, ghost: count === 0 });
        if (m > 0) lines.push([k * PER + m - 1, k * PER + m]);
      }
      if (branch && inGroup >= 5) lines.push([k * PER + 1, k * PER + 4]);
    }
    return { stars: stars, lines: lines, groups: groups };
  }

  function glint(size) { // four-point star path centred on 0,0
    var s = size, c = size * 0.14;
    return 'M0 ' + -s + 'C' + c + ' ' + -c * 1.6 + ' ' + c * 1.6 + ' ' + -c + ' ' + s + ' 0' +
      'C' + c * 1.6 + ' ' + c + ' ' + c + ' ' + c * 1.6 + ' 0 ' + s +
      'C' + -c + ' ' + c * 1.6 + ' ' + -c * 1.6 + ' ' + c + ' ' + -s + ' 0' +
      'C' + -c * 1.6 + ' ' + -c + ' ' + -c + ' ' + -c * 1.6 + ' 0 ' + -s + 'Z';
  }

  // opts: { n, mine, rows:[{id,full_name,status}], link(id)->url, animate, readout }
  function render(host, opts) {
    var rows = opts.rows || null;
    var count = rows ? rows.length : (opts.n || 0);
    var lay = layout(count);
    var minX = 0, maxX = 0, minY = 0, maxY = 0;
    lay.stars.forEach(function (s) { minX = Math.min(minX, s.x); maxX = Math.max(maxX, s.x); minY = Math.min(minY, s.y); maxY = Math.max(maxY, s.y); });
    // Fit the chart to the container's real shape so no star is ever cropped.
    var box = host.getBoundingClientRect();
    var A = box.width > 0 && box.height > 0 ? box.width / box.height : 1.5;
    var fx = A < 0.9 ? 0.56 : (A < 1.3 ? 0.58 : ORIGIN_X);
    var fy = parseFloat(host.dataset.oy || '0.5');
    var M = 80;
    var z = Math.max(1,
      (maxX + M) / ((1 - fx) * H * A), (-minX + M) / (fx * H * A),
      (maxY + M) / ((1 - fy) * H), (-minY + M) / (fy * H));
    var vbH = H * z, vbW = H * A * z, x0 = -fx * vbW, y0 = -fy * vbH;
    host._opts = opts; host._aspect = A;

    host.textContent = '';
    var s = svg('svg', { viewBox: x0 + ' ' + y0 + ' ' + vbW + ' ' + vbH, preserveAspectRatio: 'xMidYMid meet', 'class': 'sky-svg', focusable: 'false' }, host);
    // decorative unless its stars are links (organizer view), in which case they must stay reachable
    if (!opts.link) s.setAttribute('aria-hidden', 'true');

    // chart furniture: graticule rings, ecliptic, cross-hairs
    var fur = svg('g', { 'class': 'sky-furniture' }, s);
    [190, 360, 560, 800].forEach(function (rad) { svg('circle', { cx: 0, cy: 0, r: rad * z, 'vector-effect': 'non-scaling-stroke' }, fur); });
    svg('ellipse', { cx: 0, cy: 0, rx: 980 * z, ry: 250 * z, transform: 'rotate(-17)', 'class': 'ecliptic', 'vector-effect': 'non-scaling-stroke' }, fur);
    svg('line', { x1: x0, y1: 0, x2: x0 + vbW, y2: 0, 'vector-effect': 'non-scaling-stroke' }, fur);
    svg('line', { x1: 0, y1: y0, x2: 0, y2: y0 + vbH, 'vector-effect': 'non-scaling-stroke' }, fur);

    // faint catalogue stars (seeded, few): depth without clutter
    var bg = svg('g', { 'class': 'sky-catalogue' }, s), R = rng(4242);
    for (var b = 0; b < 70; b++) svg('circle', { cx: x0 + R() * vbW, cy: y0 + R() * vbH, r: (0.9 + R() * 1.4) * z }, bg);

    // constellation lines
    var lg = svg('g', { 'class': 'sky-lines' }, s), lineEls = [];
    lay.lines.forEach(function (ln) {
      var a = lay.stars[ln[0]], c = lay.stars[ln[1]];
      if (!a || !c) return;
      lineEls.push(svg('line', { x1: a.x, y1: a.y, x2: c.x, y2: c.y, 'vector-effect': 'non-scaling-stroke', 'class': (rows ? '' : (a.ghost ? 'ghost' : '')) }, lg));
    });

    // stars
    var sg = svg('g', { 'class': 'sky-stars' }, s), mineStar = null, starEls = [];
    lay.stars.forEach(function (st, idx) {
      var row = rows ? rows[idx] : null;
      var status = row ? row.status : 'LIT';
      var isMine = opts.mine === idx;
      var host_ = svg(opts.link && row ? 'a' : 'g', { 'class': 'star star-' + status.toLowerCase() + (isMine ? ' star-mine' : '') + (st.ghost ? ' star-ghost' : ''), transform: 'translate(' + st.x + ' ' + st.y + ')' }, sg);
      if (opts.link && row) { host_.setAttribute('href', opts.link(row.id)); host_.setAttribute('aria-label', row.full_name + ', ' + status.replace('_', ' ').toLowerCase()); }
      if (row) { svg('title', null, host_).textContent = row.full_name + ' (' + status.replace('_', ' ').toLowerCase() + ')'; svg('circle', { r: 17 * z, 'class': 'hit' }, host_); }
      var size = (9 + st.mag * 7) * z;
      if (status === 'CHECKED_IN') { svg('circle', { r: 15 * z, 'class': 'halo' }, host_); }
      if (status === 'INVALID') {
        svg('path', { d: 'M' + -5 * z + ' ' + -5 * z + 'L' + 5 * z + ' ' + 5 * z + 'M' + 5 * z + ' ' + -5 * z + 'L' + -5 * z + ' ' + 5 * z, 'class': 'cross', 'vector-effect': 'non-scaling-stroke' }, host_);
      } else {
        svg('path', { d: glint(isMine ? 17 * z : size), 'class': 'glint' }, host_);
        svg('circle', { r: 1.7 * z, 'class': 'core' }, host_);
      }
      if (isMine) {
        svg('circle', { r: 26 * z, 'class': 'pulse', 'vector-effect': 'non-scaling-stroke' }, host_);
        mineStar = st;
      }
      starEls.push(host_);
    });

    // "your star" label with leader line
    if (mineStar) {
      var lab = svg('g', { 'class': 'mine-label', transform: 'translate(' + mineStar.x + ' ' + mineStar.y + ')' }, s);
      var dir = (mineStar.x - x0) / vbW > 0.5 ? -1 : 1;  // flip the label inward so it never clips
      svg('line', { x1: dir * 24 * z, y1: -24 * z, x2: dir * 92 * z, y2: -78 * z, 'vector-effect': 'non-scaling-stroke' }, lab);
      var t = svg('text', { x: dir * 100 * z, y: -78 * z, 'font-size': 20 * z, 'text-anchor': dir < 0 ? 'end' : 'start' }, lab); t.textContent = 'Your star';
      if (opts.readout) {
        var ra = ((mineStar.x - x0) / vbW) * 24, dec = 90 - ((mineStar.y - y0) / vbH) * 180;
        var rh = Math.floor(ra), rm = Math.floor((ra - rh) * 60);
        opts.readout.querySelector('[data-ra]').textContent = 'RA ' + rh + 'h ' + (rm < 10 ? '0' : '') + rm + 'm';
        opts.readout.querySelector('[data-dec]').textContent = 'Dec ' + (dec >= 0 ? '+' : '−') + Math.abs(Math.round(dec)) + '°';
      }
    }

    // one orchestrated moment: the chart draws in, then your star ignites
    if (opts.animate) {
      s.classList.add('is-drawing');
      var total = Math.max(1, lineEls.length);
      lineEls.forEach(function (ln, i) {
        var len = ln.getTotalLength ? ln.getTotalLength() : 100;
        ln.style.setProperty('--len', len);
        ln.style.animationDelay = Math.min(1100, i * (900 / total)) + 'ms';
      });
      starEls.forEach(function (el, i) {
        el.style.animationDelay = Math.min(1100, i * (1000 / Math.max(1, starEls.length))) + 'ms';
      });
      var mineEl = host.querySelector('.star-mine');
      if (mineEl) mineEl.style.animationDelay = '1300ms';
    }
    return { z: z, count: count, groups: lay.groups };
  }

  // One constellation only (used on the Celestial Pass): the holder's own group, with their star lit.
  function renderGroup(host, opts) {
    var group = opts.group, total = Math.max(opts.n || 0, 1);
    var lay = layout(Math.max(total, (group + 1) * PER));
    var members = lay.stars.filter(function (st) { return Math.floor(st.i / PER) === group; });
    var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    members.forEach(function (st) { minX = Math.min(minX, st.x); maxX = Math.max(maxX, st.x); minY = Math.min(minY, st.y); maxY = Math.max(maxY, st.y); });
    var pad = 46, w = Math.max(maxX - minX + pad * 2, 160), h = Math.max(maxY - minY + pad * 2, 120);
    var cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
    host.textContent = '';
    var el = svg('svg', { viewBox: (cx - w / 2) + ' ' + (cy - h / 2) + ' ' + w + ' ' + h, 'class': 'sky-svg', 'aria-hidden': 'true', focusable: 'false' }, host);
    var lg = svg('g', { 'class': 'sky-lines' }, el);
    lay.lines.forEach(function (ln) {
      if (Math.floor(ln[0] / PER) !== group) return;
      var a = lay.stars[ln[0]], c = lay.stars[ln[1]];
      svg('line', { x1: a.x, y1: a.y, x2: c.x, y2: c.y, 'vector-effect': 'non-scaling-stroke', 'class': (ln[1] >= total ? 'ghost' : '') }, lg);
    });
    var sg = svg('g', { 'class': 'sky-stars' }, el);
    members.forEach(function (st) {
      var mine = st.i === opts.mine, unlit = st.i >= total;
      var g = svg('g', { 'class': 'star ' + (unlit ? 'star-ghost star-lit' : 'star-lit') + (mine ? ' star-mine' : ''), transform: 'translate(' + st.x + ' ' + st.y + ')' }, sg);
      svg('path', { d: glint(mine ? 15 : 6 + st.mag * 5), 'class': 'glint' }, g);
      svg('circle', { r: 1.6, 'class': 'core' }, g);
      if (mine) svg('circle', { r: 22, 'class': 'ring', 'vector-effect': 'non-scaling-stroke' }, g);
    });
  }

  // Re-fit when the container changes shape (rotation, window resize).
  if (window.ResizeObserver) {
    var ro = new ResizeObserver(function (entries) {
      entries.forEach(function (en) {
        var host = en.target, b = en.contentRect;
        if (!host._opts || !b.width || !b.height) return;
        if (Math.abs(b.width / b.height - host._aspect) / host._aspect < 0.08) return;
        var o = {}; for (var k in host._opts) o[k] = host._opts[k];
        o.animate = false;
        (host._group ? renderGroup : render)(host, o);
      });
    });
    window.AstraSkyObserve = function (host) { ro.observe(host); };
  } else { window.AstraSkyObserve = function () {}; }

  window.AstraSky = { render: render, renderGroup: renderGroup, layout: layout, PER: PER };

  // Auto-init for public pages: <div data-sky data-n="12" data-mine="3" data-animate="1">
  document.querySelectorAll('[data-sky]').forEach(function (host) {
    var mine = host.dataset.mine;
    if (host.dataset.group !== undefined) {
      renderGroup(host, { group: parseInt(host.dataset.group, 10), mine: parseInt(mine, 10), n: parseInt(host.dataset.n || '0', 10) });
      return;
    }
    var readout = host.parentNode.querySelector('[data-readout]');
    render(host, {
      n: parseInt(host.dataset.n || '0', 10),
      mine: mine === undefined || mine === '' ? null : parseInt(mine, 10),
      animate: host.dataset.animate === '1',
      readout: readout
    });
    window.AstraSkyObserve(host);
  });
})();
