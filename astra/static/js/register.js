// Forms: one submission only (with a visible busy state), confirmations, and gentle
// validation that appears after a field is left, never while typing.
(function () {
  var form = document.getElementById('register-form');
  var summary = document.getElementById('err-summary');
  if (summary) summary.focus();
  if (!form) return;

  var TYPO = { 'gmial.com': 'gmail.com', 'gmal.com': 'gmail.com', 'gmai.com': 'gmail.com', 'gamil.com': 'gmail.com',
    'gnail.com': 'gmail.com', 'gmail.co': 'gmail.com', 'gmail.con': 'gmail.com', 'gmail.cm': 'gmail.com',
    'yahoo.con': 'yahoo.com', 'yaho.com': 'yahoo.com', 'yahooo.com': 'yahoo.com', 'yahoo.co': 'yahoo.com',
    'hotmial.com': 'hotmail.com', 'hotmail.con': 'hotmail.com', 'outlok.com': 'outlook.com', 'outlook.con': 'outlook.com',
    'icloud.co': 'icloud.com', 'icloud.con': 'icloud.com' };

  function msgFor(input) { return document.getElementById('e-' + input.name); }
  function setError(input, text) {
    var field = input.closest('.field'), msg = msgFor(input);
    if (!msg) return;
    if (!msg.dataset.hint) msg.dataset.hint = msg.textContent;
    if (text) { field.classList.add('has-error'); input.setAttribute('aria-invalid', 'true'); msg.textContent = text; }
    else { field.classList.remove('has-error'); input.removeAttribute('aria-invalid'); msg.textContent = msg.dataset.hint; }
  }

  var checks = {
    full_name: function (v) { return /\p{L}.*\p{L}/u.test(v) ? '' : 'Enter your full name as it should appear on your ticket.'; },
    email: function (v) {
      v = v.trim().toLowerCase();
      if (!/^[^\s@]+@[^\s@]+\.[a-z]{2,}$/.test(v)) return 'Enter an email address like juan@gmail.com.';
      var dom = v.split('@')[1];
      return TYPO[dom] ? 'Did you mean ' + v.split('@')[0] + '@' + TYPO[dom] + '?' : '';
    },
    organization: function (v) { return v.trim() ? '' : 'Write “Independent” if you have no school or group.'; },
    phone: function (v) {
      var d = v.replace(/[\s\-.()]/g, '');
      return /^(\+?63|0)?9\d{9}$/.test(d) || /^0[2-8]\d{8}$/.test(d) || /^\+[1-9]\d{7,14}$/.test(d) ? '' : 'Enter a mobile number like 0917 123 4567.';
    }
  };

  Object.keys(checks).forEach(function (name) {
    var input = form.elements[name];
    if (!input) return;
    input.addEventListener('blur', function () { if (input.value) setError(input, checks[name](input.value)); });
    input.addEventListener('input', function () { // only clear errors while typing; never add them
      if (input.closest('.field').classList.contains('has-error') && !checks[name](input.value)) setError(input, '');
    });
  });

  // "Your ticket goes to …" so a typo is visible before submitting
  var email = form.elements.email, sendto = document.getElementById('sendto');
  function showTo() {
    var v = email.value.trim();
    if (sendto && v) { sendto.hidden = false; sendto.querySelector('strong').textContent = v; }
    else if (sendto) sendto.hidden = true;
  }
  if (email) { email.addEventListener('input', showTo); showTo(); }
})();
