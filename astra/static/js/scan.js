// Arrival Verification: camera scanning (html5-qrcode), manual Star ID, image fallback.
(function () {
  var resultEl = document.getElementById('result');
  var titleEl = resultEl.querySelector('.result-title');
  var msgEl = resultEl.querySelector('.result-msg');
  var person = resultEl.querySelector('.result-person');
  var log = document.getElementById('session-log');
  var toggle = document.getElementById('cam-toggle');
  var toggleLabel = toggle.querySelector('span');
  var finder = document.getElementById('finder');
  var snd = document.getElementById('snd-toggle');
  var soundOn = true;
  toggle.hidden = true; // the idle viewfinder has its own Start button; this one appears while live
  var bar = document.getElementById('c-bar');
  if (bar) bar.style.width = (parseFloat(bar.dataset.pct) || 0) + '%';
  var hint = document.getElementById('reader-hint');
  var busy = false, lastCode = '', lastAt = 0, resetTimer = null, scanner = null, running = false;

  var KIND = { CHECKED_IN: 'ok', DUPLICATE: 'dup', REVOKED: 'bad', INVALID: 'bad' };
  var LABEL = { CHECKED_IN: 'Star illuminated', DUPLICATE: 'Already checked in', REVOKED: 'Pass revoked', INVALID: 'Unrecognized signal' };

  // ---- audio cue (no files needed) ----
  var actx;
  function beep(kind) {
    if (!soundOn) return;
    try {
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      var seq = kind === 'ok' ? [[880, 0.09], [1320, 0.12]] : kind === 'dup' ? [[520, 0.14], [520, 0.14]] : [[180, 0.35]];
      var t = actx.currentTime;
      seq.forEach(function (n, i) {
        var o = actx.createOscillator(), g = actx.createGain();
        o.frequency.value = n[0]; o.type = 'sine';
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.01);
        g.gain.exponentialRampToValueAtTime(0.0001, t + n[1]);
        o.connect(g); g.connect(actx.destination); o.start(t); o.stop(t + n[1]);
        t += n[1] + 0.04;
      });
    } catch (e) { /* audio is optional */ }
  }

  function setField(name, value) { person.querySelector('[data-f="' + name + '"]').textContent = value || ''; }

  function showResult(d) {
    var kind = d.result ? KIND[d.result] : 'bad';
    resultEl.className = 'result result-' + kind;
    titleEl.textContent = d.title || 'Error';
    msgEl.textContent = d.message || d.error || 'Something went wrong.';
    if (d.attendee) {
      setField('name', d.attendee.name); setField('org', d.attendee.organization); setField('star', d.attendee.star_id);
      var tRow = person.querySelector('[data-f="time"]').parentNode;
      if (d.attendee.checked_in_at) {
        setField('time', new Date(d.attendee.checked_in_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'medium' }));
        tRow.hidden = false;
      } else { tRow.hidden = true; }
      person.hidden = false;
    } else { person.hidden = true; }
    clearTimeout(resetTimer);
    resetTimer = setTimeout(reset, kind === 'ok' ? 4500 : 7000);
  }

  function reset() {
    resultEl.className = 'result result-idle';
    titleEl.textContent = 'Ready to scan';
    msgEl.textContent = 'Hold a Celestial Pass in front of the camera.';
    person.hidden = true;
  }

  function addLog(d) {
    var empty = log.querySelector('.empty'); if (empty) empty.remove();
    var li = document.createElement('li');
    li.className = 'act act-' + (d.result || 'invalid').toLowerCase();
    var icon = document.createElement('span'); icon.className = 'act-icon'; icon.setAttribute('aria-hidden', 'true');
    var main = document.createElement('span'); main.className = 'act-main';
    var s = document.createElement('strong'); s.textContent = d.attendee ? d.attendee.name : 'Unrecognized code';
    var m = document.createElement('span'); m.className = 'muted'; m.textContent = d.attendee ? d.attendee.star_id : '';
    main.appendChild(s); main.appendChild(m);
    var r = document.createElement('span'); r.className = 'act-result'; r.textContent = LABEL[d.result] || 'Error';
    li.appendChild(icon); li.appendChild(main); li.appendChild(r);
    log.insertBefore(li, log.firstChild);
    while (log.children.length > 8) log.removeChild(log.lastChild);
  }

  function submit(code) {
    code = (code || '').trim();
    if (!code || busy) return Promise.resolve();
    var now = Date.now();
    if (code === lastCode && now - lastAt < 2500) return Promise.resolve(); // same QR still in frame
    lastCode = code; lastAt = now; busy = true;
    return window.astraPost('/api/scan', { code: code }).then(function (d) {
      if (d._http === 401) { location.href = '/admin/login?next=/admin/scan'; return; }
      if (!d.result) { d.title = 'Could not verify'; }
      showResult(d);
      beep(d.result ? KIND[d.result] : 'bad');
      if (d.result) addLog(d);
      if (d.stats) {
        document.getElementById('c-in').textContent = d.stats.checked_in;
        document.getElementById('c-total').textContent = d.stats.total;
        if (bar) bar.style.width = d.stats.percent + '%';
      }
    }).catch(function () {
      showResult({ title: 'Connection problem', message: 'Could not reach the server. Check the network and scan again.' });
      beep('bad');
    }).then(function () { busy = false; });
  }

  // ---- camera ----
  function startCamera() {
    if (!window.Html5Qrcode) { hint.textContent = 'Scanner library failed to load (check internet). Use manual entry or image scan.'; return; }
    scanner = scanner || new Html5Qrcode('reader');
    toggle.disabled = true;
    scanner.start({ facingMode: 'environment' },
      { fps: 10, qrbox: function (w, h) { var s = Math.floor(Math.min(w, h) * 0.75); return { width: s, height: s }; } },
      function (text) { submit(text); }, function () {})
      .then(function () { running = true; toggleLabel.textContent = 'Stop camera'; toggle.hidden = false; finder.classList.add('is-live'); hint.textContent = 'Scanning. Hold the QR code inside the frame.'; })
      .catch(function (err) {
        hint.textContent = 'Camera unavailable: ' + (err && err.message ? err.message : err) + '. Allow camera access, or use manual entry.';
      }).then(function () { toggle.disabled = false; });
  }
  function stopCamera() {
    toggle.disabled = true;
    scanner.stop().catch(function () {}).then(function () {
      running = false; toggleLabel.textContent = 'Start camera'; toggle.hidden = true; finder.classList.remove('is-live'); hint.textContent = 'Camera is off.'; toggle.disabled = false;
    });
  }
  toggle.addEventListener('click', function () { running ? stopCamera() : startCamera(); });
  document.getElementById('cam-start').addEventListener('click', function () { if (!running) startCamera(); });
  snd.addEventListener('click', function () {
    soundOn = !soundOn; snd.setAttribute('aria-pressed', String(soundOn));
    snd.querySelector('span').textContent = soundOn ? 'Sound on' : 'Sound off';
  });

  // ---- image fallback ----
  document.getElementById('file-scan').addEventListener('change', function (e) {
    var f = e.target.files[0]; e.target.value = '';
    if (!f || !window.Html5Qrcode) return;
    var tmp = scanner || new Html5Qrcode('reader');
    tmp.scanFile(f, false).then(function (text) { lastCode = ''; submit(text); })
      .catch(function () { showResult({ title: 'Unrecognized Signal', message: 'No QR code could be read from that image.' }); beep('bad'); });
  });

  // ---- manual Star ID ----
  document.getElementById('manual').addEventListener('submit', function (e) {
    e.preventDefault();
    var input = document.getElementById('manual-code');
    lastCode = ''; submit(input.value.toUpperCase()).then(function () { input.value = ''; input.focus(); });
  });
})();
