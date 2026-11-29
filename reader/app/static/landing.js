(function () {
  var dlg = document.getElementById('pv');
  var frame = document.getElementById('pv-frame');
  var titleEl = document.getElementById('pv-title');
  var tabs = document.querySelectorAll('#pv-tabs [data-preview-open]');
  if (!dlg || !frame) return;

  function open(slug) {
    if (!slug) return;
    frame.src = '/preview/' + encodeURIComponent(slug);
    Array.prototype.forEach.call(tabs, function (t) {
      t.setAttribute('aria-selected', t.dataset.previewOpen === slug ? 'true' : 'false');
    });
    var active = document.querySelector('#pv-tabs [aria-selected="true"]');
    if (active) titleEl.textContent = active.textContent;
    document.body.classList.add('pv-open');
    if (typeof dlg.showModal === 'function') {
      if (!dlg.open) dlg.showModal();
    } else { dlg.setAttribute('open', ''); }
  }

  function close() {
    if (dlg.open && typeof dlg.close === 'function') dlg.close();
    else dlg.removeAttribute('open');
    frame.src = 'about:blank';
    document.body.classList.remove('pv-open');
  }

  document.addEventListener('click', function (e) {
    var go = e.target.closest('[data-goto]');
    if (go) {
      var target = document.getElementById(go.dataset.goto);
      if (target) {
        e.preventDefault();
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        var first = target.querySelector('input, textarea');
        if (first) setTimeout(function () { first.focus({ preventScroll: true }); }, 400);
      }
      return;
    }
    var trigger = e.target.closest('[data-preview-open]');
    if (trigger) { e.preventDefault(); open(trigger.dataset.previewOpen); return; }
    if (e.target.closest('#pv-close') || e.target === dlg) close();
  });

  dlg.addEventListener('close', function () {
    frame.src = 'about:blank';
    document.body.classList.remove('pv-open');
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && dlg.open) close();
  });
})();
