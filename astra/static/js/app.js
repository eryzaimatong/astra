// Shared helpers: local-time rendering, print buttons, CSRF-aware fetch.
(function () {
  function localise(root) {
    (root || document).querySelectorAll('time[data-local]').forEach(function (el) {
      var d = new Date(el.getAttribute('datetime'));
      if (!isNaN(d)) {
        el.textContent = el.closest('table.data')
          ? d.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
          : d.toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
        el.title = d.toISOString();
      }
    });
  }
  window.AstraLocalise = localise;
  localise();

  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-print]')) window.print();
  });

  window.astraPost = function (url, body) {
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': document.body.dataset.csrf },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        data._http = r.status;
        return data;
      });
    });
  };
})();

// Copy-to-clipboard buttons: <button data-copy="input-id">
document.addEventListener('click', function (e) {
  var b = e.target.closest('[data-copy]');
  if (!b) return;
  var input = document.getElementById(b.dataset.copy);
  if (!input) return;
  input.select();
  var done = function () { var t = b.textContent; b.textContent = 'Copied'; setTimeout(function () { b.textContent = t; }, 1600); };
  if (navigator.clipboard) navigator.clipboard.writeText(input.value).then(done, function () { document.execCommand('copy'); done(); });
  else { document.execCommand('copy'); done(); }
});

// Every form: submit once, show a busy label, ask first when data-confirm is set.
(function () {
  // ---- single submit + busy state + optional confirm ----
  document.querySelectorAll('form[data-busy], form[data-confirm]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) { e.preventDefault(); return; }
      if (form.dataset.sent) { e.preventDefault(); return; }
      form.dataset.sent = '1';
      form.setAttribute('aria-busy', 'true');
      var btn = e.submitter || form.querySelector('[type=submit]');
      setTimeout(function () { // after the browser has captured the submitter's value
        form.querySelectorAll('[type=submit]').forEach(function (b) { b.disabled = true; });
        if (btn && form.dataset.busy) { btn.dataset.label = btn.textContent; btn.textContent = form.dataset.busy; }
      }, 0);
      // if the network drops, let them try again instead of leaving a dead button
      setTimeout(function () {
        delete form.dataset.sent; form.removeAttribute('aria-busy');
        form.querySelectorAll('[type=submit]').forEach(function (b) { b.disabled = false; if (b.dataset.label) b.textContent = b.dataset.label; });
      }, 20000);
    });
  });

})();
