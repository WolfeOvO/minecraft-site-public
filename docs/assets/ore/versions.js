/* One version DOM, compact by default; storage failure never blocks navigation. */
(function () {
  'use strict';
  function mount() {
    const browsers = [...document.querySelectorAll('[data-version-browser]')];
    if (!browsers.length) return;
    let view = 'list';
    try { if (localStorage.getItem('ore-version-view') === 'cards') view = 'cards'; } catch (_) {}
    function apply(next) {
      for (const browser of browsers) {
        browser.dataset.versionView = next;
        for (const button of browser.querySelectorAll('button[data-version-view]')) {
          button.setAttribute('aria-pressed', String(button.dataset.versionView === next));
        }
      }
    }
    for (const browser of browsers) {
      if (browser.dataset.versionReady) continue;
      browser.dataset.versionReady = 'true';
      const toolbar = browser.querySelector('[data-version-toolbar]');
      if (!toolbar) continue;
      toolbar.addEventListener('click', function (event) {
        const button = event.target.closest('button[data-version-view]');
        if (!button || !toolbar.contains(button)) return;
        const next = button.dataset.versionView;
        if (next !== 'cards' && next !== 'list') return;
        apply(next);
        try { localStorage.setItem('ore-version-view', next); } catch (_) {}
      });
      toolbar.hidden = false;
    }
    apply(view);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once:true});
  else mount();
})();
