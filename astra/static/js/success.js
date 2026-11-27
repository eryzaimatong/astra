// Success page: update the email notice once the background send finishes.
(function () {
  var note = document.getElementById('email-note');
  if (!note || note.dataset.state !== 'pending') return;
  var text = note.querySelector('span'); var tries = 0;
  var timer = setInterval(function () {
    tries++;
    fetch(note.dataset.statusUrl, { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d.email_status === 'pending' && tries < 20) return;
        clearInterval(timer);
        if (d.email_status === 'sent') text.textContent = 'A confirmation email with your pass has been sent. Check your inbox.';
        else if (d.email_status === 'saved_locally') text.textContent = "Email delivery isn't configured on this server, so no email was sent. Please save your pass below.";
        else if (d.email_status === 'failed') text.textContent = "We couldn't send the confirmation email. Please save your pass below; the organizers can resend it.";
      })
      .catch(function () { clearInterval(timer); });
  }, 1500);
})();
