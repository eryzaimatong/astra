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
