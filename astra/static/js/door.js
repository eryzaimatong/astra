// Door check-in. Built for a queue: one big unmistakable verdict, sound + vibration,
// manual search and walk-ins for when QR fails, and loud, honest behaviour when offline.
(function () {
  var door = document.getElementById('door');
  if (!door) return;
  var API = door.dataset.api, EVENT = door.dataset.event, CSRF = document.body.dataset.csrf;
  var Q_KEY = 'astra-offline-' + EVENT;
  var $ = function (id) { return document.getElementById(id); };
  var result = $('result'), title = result.querySelector('.verdict-title'), msg = result.querySelector('.verdict-msg');
  var person = result.querySelector('.verdict-person'), undoBtn = $('undo'), log = $('session-log');
  var soundOn = true, busy = false, lastCode = '', lastAt = 0, resetTimer = null, lastAttendee = null;

  var KIND = { CHECKED_IN: 'ok', DUPLICATE: 'dup', REVOKED: 'bad', CANCELLED: 'bad', WRONG_EVENT: 'bad', INVALID: 'bad', OFFLINE: 'off' };

  // ---------- network ----------
  function post(path, body) {
    return fetch(API + path, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { d._http = r.status; return d; }); });
  }
  function signedOut(d) { if (d._http === 401) { location.reload(); return true; } return false; }

  // ---------- feedback ----------
  var actx;
  function cue(kind) {
    if (navigator.vibrate) navigator.vibrate(kind === 'ok' ? 80 : kind === 'dup' ? [80, 60, 80] : [250, 80, 250]);
    if (!soundOn) return;
    try {
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      var seq = kind === 'ok' ? [[880, .09], [1320, .14]] : kind === 'dup' ? [[560, .14], [560, .14]] : [[170, .4]];
      var t = actx.currentTime;
      seq.forEach(function (n) {
        var o = actx.createOscillator(), g = actx.createGain();
        o.frequency.value = n[0];
        g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(.35, t + .01); g.gain.exponentialRampToValueAtTime(.0001, t + n[1]);
        o.connect(g); g.connect(actx.destination); o.start(t); o.stop(t + n[1]); t += n[1] + .05;
      });
    } catch (e) { /* sound is optional */ }
  }

  function field(name, v) { person.querySelector('[data-f="' + name + '"]').textContent = v || ''; }

  function verdict(d) {
    var kind = KIND[d.result] || 'bad';
    result.className = 'verdict verdict-' + kind;
    title.textContent = d.title || 'Couldn’t verify';
    msg.textContent = d.message || d.error || 'Something went wrong. Try again.';
    if (d.attendee) {
      field('name', d.attendee.name); field('org', d.attendee.organization); field('star', d.attendee.star_id);
      person.hidden = false;
    } else person.hidden = true;
    lastAttendee = d.result === 'CHECKED_IN' && d.attendee ? d.attendee : null;
    undoBtn.hidden = !lastAttendee;
    if (d.stats) counts(d.stats);
    cue(kind);
    clearTimeout(resetTimer);
    resetTimer = setTimeout(idle, kind === 'ok' ? 6000 : 10000);
  }
  function idle() {
    result.className = 'verdict verdict-idle';
    title.textContent = 'Ready';
    msg.textContent = 'Point the camera at a ticket QR code.';
    person.hidden = true; undoBtn.hidden = true; lastAttendee = null;
  }
  function counts(s) {
    $('c-in').textContent = s.checked_in; $('c-total').textContent = s.total;
    $('c-bar').style.width = (s.percent || 0) + '%';
  }
  $('c-bar').style.width = (parseFloat($('c-bar').dataset.pct) || 0) + '%';

  var LABEL = { CHECKED_IN: 'Checked in', DUPLICATE: 'Already in', REVOKED: 'Revoked', CANCELLED: 'Cancelled', WRONG_EVENT: 'Wrong event', INVALID: 'Not valid', OFFLINE: 'Saved offline', UNDONE: 'Undone' };
  function addLog(res, name, sub) {
    var empty = log.querySelector('.empty'); if (empty) empty.remove();
    var li = document.createElement('li'); li.className = 'act act-' + res.toLowerCase();
    var icon = document.createElement('span'); icon.className = 'act-icon';
    var main = document.createElement('span'); main.className = 'act-main';
    var s = document.createElement('strong'); s.textContent = name || 'Unrecognized code';
    var m = document.createElement('span'); m.className = 'muted'; m.textContent = sub || '';
    var r = document.createElement('span'); r.className = 'act-result'; r.textContent = LABEL[res] || res;
    var t = document.createElement('span'); t.className = 'act-time';
    t.textContent = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    main.appendChild(s); main.appendChild(m); li.appendChild(icon); li.appendChild(main); li.appendChild(r); li.appendChild(t);
    log.insertBefore(li, log.firstChild);
    while (log.children.length > 12) log.removeChild(log.lastChild);
  }

  // ---------- offline queue: saved, never silently "verified" ----------
  function queue() { try { return JSON.parse(localStorage.getItem(Q_KEY) || '[]'); } catch (e) { return []; } }
  function saveQueue(q) { try { localStorage.setItem(Q_KEY, JSON.stringify(q)); } catch (e) {} showOffline(); }
  function showOffline() {
    var n = queue().length;
    $('q-count').textContent = n;
    $('offline').hidden = navigator.onLine && n === 0;
  }
  function sync() {
    var q = queue();
    if (!q.length || !navigator.onLine) return;
    var item = q[0];
    post('/scan', { code: item.code }).then(function (d) {
      if (signedOut(d)) return;
      if (!d.result) {
        // 5xx or a stale session (csrf): keep it and try later. Any other refusal won't change on retry,
        // so set it aside instead of letting it block every scan queued behind it.
        if (d._http >= 500 || d.code === 'csrf') return;
        q.shift(); saveQueue(q);
        addLog('INVALID', null, 'Could not sync an offline scan (' + (d.error || ('HTTP ' + d._http)).replace(/\.$/, '') + '). Check this person manually.');
        sync();
        return;
      }
      q.shift(); saveQueue(q);
      addLog(d.result, d.attendee ? d.attendee.name : null, 'Synced from offline' + (d.result === 'DUPLICATE' ? ': was already in' : ''));
      if (d.stats) counts(d.stats);
      sync();
    }).catch(function () {});
  }
  window.addEventListener('online', function () { showOffline(); sync(); });
  window.addEventListener('offline', showOffline);
  setInterval(sync, 15000);
  showOffline(); sync();

  // ---------- scanning ----------
  function submit(code) {
    code = (code || '').trim();
    if (!code || busy) return Promise.resolve();
    var now = Date.now();
    if (code === lastCode && now - lastAt < 3000) return Promise.resolve(); // same QR still in view
    lastCode = code; lastAt = now;
    if (!navigator.onLine) return offline(code);
    busy = true;
    return post('/scan', { code: code }).then(function (d) {
      if (signedOut(d)) return;
      if (!d.result) { verdict({ title: 'Couldn’t verify', message: d.error || 'Try again.' }); return; }
      verdict(d);
      addLog(d.result, d.attendee ? d.attendee.name : null, d.attendee ? d.attendee.organization : d.message);
    }).catch(function () { return offline(code); }).then(function () { busy = false; });
  }
  function offline(code) {
    var q = queue(); q.push({ code: code, at: Date.now() }); saveQueue(q);
    verdict({ result: 'OFFLINE', title: 'Saved, not verified', message: 'No connection. This scan will be checked when the signal is back. Look at their ticket before admitting.' });
    addLog('OFFLINE', null, 'Waiting to sync');
    return Promise.resolve();
  }

  undoBtn.addEventListener('click', function () {
    if (!lastAttendee) return;
    var who = lastAttendee;
    post('/undo', { attendee_id: who.id }).then(function (d) {
      if (signedOut(d)) return;
      if (d.stats) counts(d.stats);
      addLog('UNDONE', who.name, d.message);
      idle(); title.textContent = 'Undone'; msg.textContent = who.name + ' is no longer checked in.';
      clearTimeout(resetTimer); resetTimer = setTimeout(idle, 6000);  // don't let the earlier result's timer erase this
    });
  });

  // camera (html5-qrcode)
  var scanner = null, running = false, toggle = $('cam-toggle'), finder = $('finder'), hint = $('reader-hint');
  function start() {
    if (!window.Html5Qrcode) { hint.textContent = 'The scanner didn’t load (no internet?). Use Find by name below.'; return; }
    scanner = scanner || new Html5Qrcode('reader');
    scanner.start({ facingMode: 'environment' },
      { fps: 12, qrbox: function (w, h) { var s = Math.floor(Math.min(w, h) * .72); return { width: s, height: s }; } },
      function (text) { submit(text); }, function () {})
      .then(function () { running = true; finder.classList.add('is-live'); toggle.hidden = false; })
      .catch(function (err) {
        hint.textContent = 'Camera blocked or unavailable. Allow camera access in your browser settings, or use Find by name. (' + (err && err.name || err) + ')';
      });
  }
  function stop() {
    scanner.stop().catch(function () {}).then(function () { running = false; finder.classList.remove('is-live'); toggle.hidden = true; });
  }
  $('cam-start').addEventListener('click', start);
  toggle.addEventListener('click', function () { running ? stop() : start(); });
  $('snd-toggle').addEventListener('click', function () {
    soundOn = !soundOn; this.setAttribute('aria-pressed', String(soundOn));
    this.querySelector('span').textContent = soundOn ? 'Sound on' : 'Sound off';
  });
  $('file-scan').addEventListener('change', function (e) {
    var f = e.target.files[0]; e.target.value = '';
    if (!f || !window.Html5Qrcode) return;
    (scanner || new Html5Qrcode('reader')).scanFile(f, false).then(function (t) { lastCode = ''; submit(t); })
      .catch(function () { verdict({ result: 'INVALID', title: 'No QR found', message: 'That photo has no readable QR code. Try Find by name.' }); });
  });

  // ---------- tabs ----------
  var tabs = [$('tab-find'), $('tab-walk')], panels = [$('panel-find'), $('panel-walk')];
  tabs.forEach(function (t, i) {
    t.addEventListener('click', function () { select(i); });
    t.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { var j = (i + 1) % 2; select(j); tabs[j].focus(); }
    });
  });
  function select(i) {
    tabs.forEach(function (t, k) { t.setAttribute('aria-selected', String(k === i)); t.tabIndex = k === i ? 0 : -1; panels[k].hidden = k !== i; });
  }

  // ---------- find by name ----------
  var findQ = $('find-q'), results = $('find-results'), timer;
  findQ.addEventListener('input', function () {
    clearTimeout(timer);
    var q = findQ.value.trim();
    if (q.length < 2) { results.textContent = ''; return; }
    timer = setTimeout(function () {
      fetch(API + '/search?q=' + encodeURIComponent(q), { credentials: 'same-origin' })
        .then(function (r) { if (r.status === 401) { location.reload(); } return r.json(); })
        .then(function (d) { render(d.results || []); })
        .catch(function () { results.textContent = 'Search needs a connection.'; });
    }, 220);
  });
  function render(list) {
    results.textContent = '';
    if (!list.length) { var li = document.createElement('li'); li.className = 'empty'; li.textContent = 'No match. Check the spelling, or register them as a walk-in.'; results.appendChild(li); return; }
    list.forEach(function (p) {
      var li = document.createElement('li'); li.className = 'find-row';
      var who = document.createElement('span');
      var n = document.createElement('strong'); n.textContent = p.name;
      var s = document.createElement('span'); s.className = 'muted'; s.textContent = [p.organization, p.star_id, p.email].filter(Boolean).join('  ');
      who.appendChild(n); who.appendChild(s); li.appendChild(who);
      var b = document.createElement('button'); b.type = 'button';
      if (p.status === 'CHECKED_IN') { b.className = 'btn btn-ghost btn-sm'; b.disabled = true; b.textContent = 'Already in'; }
      else if (p.status !== 'REGISTERED') { b.className = 'btn btn-ghost btn-sm'; b.disabled = true; b.textContent = p.status === 'CANCELLED' ? 'Cancelled' : 'Revoked'; }
      else {
        b.className = 'btn btn-primary btn-sm'; b.textContent = 'Check in';
        b.addEventListener('click', function () {
          b.disabled = true;
          post('/checkin', { attendee_id: p.id }).then(function (d) {
            if (signedOut(d)) return;
            verdict(d); addLog(d.result, p.name, 'Checked in by name');
            b.textContent = 'Checked in'; findQ.value = ''; results.textContent = ''; findQ.focus();
          }).catch(function () { b.disabled = false; verdict({ title: 'No connection', message: 'Try again when the signal is back.' }); });
        });
      }
      li.appendChild(b); results.appendChild(li);
    });
  }

  // ---------- walk-in ----------
  var walk = $('panel-walk'), walkMsg = $('walk-msg');
  walk.addEventListener('submit', function (e) {
    e.preventDefault();
    var f = walk.elements, btn = walk.querySelector('[type=submit]');
    btn.disabled = true; walkMsg.textContent = 'Registering…';
    post('/walkin', { full_name: f.full_name.value, email: f.email.value, organization: f.organization.value,
      phone: f.phone.value, consent: f.consent.checked }).then(function (d) {
      btn.disabled = false;
      if (signedOut(d)) return;
      if (!d.result) {
        walkMsg.textContent = d.errors ? Object.keys(d.errors).map(function (k) { return d.errors[k]; }).join(' ') : (d.error || 'Couldn’t register.');
        return;
      }
      walkMsg.textContent = 'Done. Their ticket was emailed to ' + f.email.value + '.';
      verdict(d); addLog(d.result, d.attendee.name, 'Walk-in'); walk.reset(); f.full_name.focus();
    }).catch(function () { btn.disabled = false; walkMsg.textContent = 'No connection. Write their details down and add them when the signal is back.'; });
  });
})();
