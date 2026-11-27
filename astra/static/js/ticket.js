// Ticket page: deliver the queued email right away (serverless has no background worker),
// then report the outcome without ever blocking the ticket itself.
(function () {
  var line = document.getElementById('mail-line');
  if (!line) return;
  var text = line.querySelector('span');
  var MSG = {
    sent: 'A copy was emailed. Check Spam or Promotions if you don’t see it.',
    failed: 'We couldn’t email your ticket yet. We’ll keep trying; meanwhile, save the image above. It works at the door.'
  };
  function show(state) {
    line.dataset.state = state;
    if (MSG[state]) text.textContent = MSG[state];
  }
  if (line.dataset.state === 'sent' || line.dataset.state === 'failed') return;
  var csrf = document.body.dataset.csrf;
  fetch(line.dataset.send, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf } })
    .then(function (r) { return r.json(); })
    .then(function (d) {
      show(d.email_status);
      if (d.email_status !== 'sent' && d.email_status !== 'failed') {
        var n = 0, t = setInterval(function () {
          fetch(line.dataset.status, { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (s) {
            show(s.email_status);
            if (++n > 6 || s.email_status === 'sent' || s.email_status === 'failed') clearInterval(t);
          }).catch(function () { clearInterval(t); });
        }, 4000);
      }
    })
    .catch(function () { text.textContent = 'You seem to be offline. Your ticket above still works; save the image.'; });
})();
