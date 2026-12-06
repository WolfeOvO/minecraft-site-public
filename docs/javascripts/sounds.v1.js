/* 游戏版本库操作音效；音源与许可见 /gamelib/assets/sounds/SOURCE.txt。 */
(function () {
  'use strict';
  if (!/^\/gamelib(?:\/|$)/.test(location.pathname) || window.__gamelibSounds) return;
  window.__gamelibSounds = true;
  var doc = document, key = 'gamelib-ui-sound', enabled = true, volume = 0.28;
  try { enabled = localStorage.getItem(key) !== '0'; } catch (_) {}
  var base = '/gamelib/assets/sounds/';
  var paths = {
    click: 'click.d712a3a3.ogg', button: 'button.e4134d87.ogg',
    open: 'drawer_open.18d8c593.ogg', close: 'drawer_close.c8d88ef5.ogg',
    pop: 'pop.1e07fadc.ogg', hide: 'hide.6a4404f9.ogg', toast: 'toast.dc1ec212.ogg'
  };
  var audio = {}, lastAt = -Infinity, active = null, gestureAt = -Infinity, pendingCopy = null;
  var gestureTask = false, gestureGeneration = 0, closingSurface = null;
  function closeIntent(event) {
    var target = event.target, surface = target.closest && target.closest('dialog');
    if (surface && (event.key === 'Escape' || target === surface ||
        (target.closest && target.closest('.ore-dialog-head button,[data-ore-action="close"],[data-ore-action="close-outline"]')))) closingSurface = surface;
  }
  function rememberGesture() {
    gestureAt = performance.now(); gestureTask = true;
    var generation = ++gestureGeneration;
    // MutationObserver runs before the next task. A long layout is not an expired user action.
    setTimeout(function () { if (generation === gestureGeneration) gestureTask = false; }, 0);
  }
  function hasGesture() { return gestureTask || performance.now() - gestureAt < 1800; }
  function track(kind) {
    if (audio[kind]) return audio[kind];
    var sound = new Audio(base + paths[kind]);
    sound.preload = 'auto'; sound.volume = volume; audio[kind] = sound;
    return sound;
  }
  function play(kind) {
    if (!enabled || doc.hidden || !paths[kind]) return;
    var now = performance.now();
    if (now - lastAt < 45) return; // Label activation must not double with its forwarded input click.
    lastAt = now;
    try {
      var sound = track(kind);
      if (active) active.pause();
      active = sound; sound.currentTime = 0;
      var result = sound.play();
      if (result && result.catch) result.catch(function () {});
    } catch (_) { /* No audio failure may block navigation or a download. */ }
  }
  function update() {
    doc.querySelectorAll('[data-gamelib-sound-toggle]').forEach(function (button) {
      button.setAttribute('aria-pressed', String(enabled));
      button.setAttribute('aria-label', enabled ? '关闭操作音效' : '开启操作音效');
      button.title = enabled ? '关闭操作音效' : '开启操作音效';
      button.dataset.enabled = String(enabled);
    });
    doc.querySelectorAll('[data-gamelib-sound-setting] input').forEach(function (input) { input.checked = enabled; });
  }
  function setEnabled(value) {
    enabled = value;
    try { localStorage.setItem(key, enabled ? '1' : '0'); } catch (_) {}
    update();
    if (enabled) play('click');
    else Object.keys(audio).forEach(function (name) { try { audio[name].pause(); } catch (_) {} });
  }
  var speaker = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4 5 9H2v6h3l6 5Z"/><path class="gamelib-sound-on" d="M15 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/><path class="gamelib-sound-off" d="m16 9 6 6m0-6-6 6"/></svg>';
  function mount() {
    var shell = doc.querySelector('.ore-appbar');
    var host = shell ? null : doc.querySelector('.md-header__inner');
    var existing = doc.querySelector('[data-gamelib-sound-toggle]');
    if (existing && !host) existing.remove();
    if (host && !existing) {
      var button = doc.createElement('button'); button.type = 'button'; button.dataset.gamelibSoundToggle = '';
      button.className = 'md-header__button md-icon gamelib-sound-toggle'; button.innerHTML = speaker; host.appendChild(button);
    }
    doc.querySelectorAll('.ore-dialog-body').forEach(function (body) {
      if (!body.querySelector('.ore-setting-row') || body.querySelector('[data-gamelib-sound-setting]')) return;
      var row = doc.createElement('label'); row.className = 'ore-setting-row'; row.dataset.gamelibSoundSetting = '';
      var text = doc.createElement('span'); text.textContent = '操作音效';
      var input = doc.createElement('input'); input.type = 'checkbox'; input.checked = enabled;
      input.addEventListener('change', function () { setEnabled(input.checked); });
      row.append(text, input);
      var note = doc.createElement('small'); note.className = 'gamelib-sound-note'; note.textContent = '轻音量操作反馈；开关保存在此浏览器。';
      body.append(row, note);
    });
    update();
  }
  function observeDialog(surface) {
    if (surface.__gamelibSoundBound) return;
    surface.__gamelibSoundBound = true;
    var wasOpen = surface.open, phase = surface.dataset.orePhase || '';
    var drawer = surface.classList.contains('ore-drawer');
    new MutationObserver(function () {
      var isOpen = surface.open, next = surface.dataset.orePhase || '';
      if (hasGesture() || closingSurface === surface) {
        if (!wasOpen && isOpen) play(drawer ? 'open' : 'pop');
        else if (wasOpen && ((!isOpen && phase !== 'closing') || (next === 'closing' && phase !== 'closing'))) play(drawer ? 'close' : 'hide');
      }
      if (wasOpen && !isOpen && closingSurface === surface) closingSurface = null;
      wasOpen = isOpen; phase = next;
    }).observe(surface, { attributes: true, attributeFilter: ['open', 'data-ore-phase'] });
  }
  function observeStatus(status) {
    if (status.__gamelibSoundBound) return;
    status.__gamelibSoundBound = true;
    new MutationObserver(function () {
      if (!pendingCopy) return;
      if (/复制失败|copy failed/i.test(status.textContent)) { pendingCopy = null; return; }
      if (!/已复制|copied/i.test(status.textContent)) return;
      pendingCopy = null; play('toast');
    }).observe(status, { childList: true, characterData: true, subtree: true });
  }
  function observeSearch(surface) {
    if (surface.__gamelibSoundBound) return;
    surface.__gamelibSoundBound = true;
    var wasOpen = surface.classList.contains('gs--open');
    if (wasOpen && hasGesture()) play('pop');
    new MutationObserver(function () {
      var isOpen = surface.classList.contains('gs--open');
      if (wasOpen !== isOpen && hasGesture()) play(isOpen ? 'pop' : 'hide');
      wasOpen = isOpen;
    }).observe(surface, { attributes: true, attributeFilter: ['class'] });
  }
  function scan(root) {
    if (root.nodeType !== 1) return;
    if (root.matches('dialog')) observeDialog(root);
    if (root.matches('.gs')) observeSearch(root);
    if (root.matches('.md-dialog__inner,.ore-toast')) observeStatus(root);
    root.querySelectorAll('dialog').forEach(observeDialog);
    root.querySelectorAll('.gs').forEach(observeSearch);
    root.querySelectorAll('.md-dialog__inner,.ore-toast').forEach(observeStatus);
  }
  window.addEventListener('keydown', function (event) { if (event.isTrusted) { rememberGesture(); closeIntent(event); } }, true);
  doc.addEventListener('pointerdown', function (event) { if (event.isTrusted) rememberGesture(); }, true);
  doc.addEventListener('click', function (event) {
    if (!event.isTrusted || event.button !== 0) return;
    rememberGesture();
    closeIntent(event);
    var target = event.target.closest && event.target.closest('button,a[href],a[tabindex],summary,label,input[type=checkbox],input[type=radio],[role=button]');
    if (!target || target.disabled || target.getAttribute('aria-disabled') === 'true' || target.closest('[data-sound="off"]')) return;
    if (target.hasAttribute('data-gamelib-sound-toggle')) { setEnabled(!enabled); return; }
    if (target.closest('[data-gamelib-sound-setting]')) return; // change owns this preference.
    if (target.matches('.md-search__button,label[for="__search"],[data-gs-close],[aria-label="搜索"]') || target.closest('[data-gs-close]')) return; // Search surface owns feedback.
    if (target.matches('.ore-copy,.md-clipboard,.md-code__button[data-md-type="copy"],[data-md-type="copy"]')) {
      pendingCopy = { at: performance.now() }; return; // Only the theme's real success notification plays toast.
    }
    if (target.matches('[data-ore-action]') && !target.matches('[data-ore-action="top"]')) return; // Dialog observer owns open/close, including Escape/backdrop.
    if (target.matches('summary')) { play(target.parentElement.open ? 'close' : 'open'); return; }
    if (target.matches('.ore-tree-toggle')) { play(target.getAttribute('aria-expanded') === 'true' ? 'close' : 'open'); return; }
    if (target.matches('.dl-opts__btn')) { play(target.getAttribute('aria-expanded') === 'true' ? 'hide' : 'pop'); return; }
    if (target.matches('label[for]')) {
      var input = doc.getElementById(target.htmlFor);
      if (input && input.type === 'checkbox' && (input.dataset.mdToggle === 'drawer' || input.id === '__drawer')) { play(input.checked ? 'close' : 'open'); return; }
      if (input && input.dataset.mdToggle === 'search') { play(input.checked ? 'hide' : 'pop'); return; }
      if (input && input.disabled) return;
    }
    play(target.matches('.mc-button,.dl-opts__item,a[download],.md-button--primary') ? 'button' : 'click');
  }, true); // Download menus stop bubbling; capture is required and never cancels their action.
  window.addEventListener('storage', function (event) {
    if (event.key !== key) return;
    enabled = event.newValue !== '0'; update();
    if (!enabled && active) { try { active.pause(); } catch (_) {} }
  });
  function start() {
    var style = doc.createElement('style'); style.dataset.gamelibSoundStyle = '';
    style.textContent = '.gamelib-sound-toggle{flex:0 0 40px!important;width:40px!important;height:40px!important;min-width:40px!important;display:inline-flex!important;align-items:center;justify-content:center;padding:8px!important;margin-inline:2px!important;border:0;background:transparent;color:inherit;cursor:pointer}.gamelib-sound-toggle svg{width:22px;height:22px}.gamelib-sound-toggle:focus-visible{outline:2px solid currentColor;outline-offset:-3px}.gamelib-sound-toggle .gamelib-sound-off,.gamelib-sound-toggle[data-enabled=false] .gamelib-sound-on{display:none}.gamelib-sound-toggle[data-enabled=false] .gamelib-sound-off{display:initial}.gamelib-sound-note{display:block;margin-top:8px}';
    doc.head.appendChild(style); mount(); scan(doc.body);
    new MutationObserver(function (records) {
      var remount = false;
      records.forEach(function (record) {
        record.addedNodes.forEach(function (node) {
          if (node.nodeType !== 1) return;
          scan(node);
          if (node.matches('.ore-appbar,.ore-dialog-body,.ore-setting-row,.md-header__inner') || node.querySelector('.ore-appbar,.ore-dialog-body,.ore-setting-row,.md-header__inner')) remount = true;
        });
      });
      if (remount) mount();
    }).observe(doc.body, { childList: true, subtree: true });
    if (window.document$ && typeof window.document$.subscribe === 'function') window.document$.subscribe(mount);
    if (enabled) Object.keys(paths).forEach(function (kind) { try { track(kind).load(); } catch (_) {} });
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', start); else start();
})();
