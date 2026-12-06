/* Portal-only progressive enhancement: true links remain the no-JS fallback. */
(function () {
  'use strict';
  function each(nodes, fn) { Array.prototype.forEach.call(nodes, fn); }
  function init() {
    each(document.querySelectorAll('[data-mc-wiki="1"]'), function (root) {
      if (root.getAttribute('data-mc-tabs-ready') === '1') return;
      var tabs = root.querySelectorAll('[data-mc-family]');
      var panels = root.querySelectorAll('[data-mc-family-panel]');
      var releases = root.querySelectorAll('[data-mc-latest-family]');
      if (tabs.length !== 3 || panels.length !== 3 || releases.length !== 3) return;
      var key = 'mc-portal-family';
      var current = 'java';
      function exists(value) {
        var found = false;
        each(tabs, function (tab) { if (tab.getAttribute('data-mc-family') === value) found = true; });
        return found;
      }
      try { var saved = localStorage.getItem(key); if (exists(saved)) current = saved; } catch (ignore) {}
      tabs[0].parentNode.setAttribute('role', 'tablist');
      tabs[0].parentNode.setAttribute('aria-label', '选择游戏版别');
      each(panels, function (panel) {
        panel.setAttribute('role', 'tabpanel');
        panel.setAttribute('tabindex', '0');
        panel.setAttribute('aria-labelledby', 'mc-wiki-tab-' + panel.getAttribute('data-mc-family-panel'));
      });
      each(releases, function (panel) {
        var family = panel.getAttribute('data-mc-latest-family');
        panel.setAttribute('id', 'mc-wiki-latest-' + family);
        panel.setAttribute('role', 'region');
        panel.setAttribute('aria-labelledby', 'mc-wiki-tab-' + family);
      });
      function activate(value, focus, remember) {
        if (!exists(value)) return;
        current = value;
        each(tabs, function (tab) {
          var selected = tab.getAttribute('data-mc-family') === value;
          tab.setAttribute('role', 'tab');
          tab.setAttribute('aria-selected', selected ? 'true' : 'false');
          tab.setAttribute('tabindex', selected ? '0' : '-1');
          tab.setAttribute('aria-controls', 'mc-wiki-panel-' + tab.getAttribute('data-mc-family') + ' mc-wiki-latest-' + tab.getAttribute('data-mc-family'));
          if (focus && selected) {
            tab.focus();
            if (tab.scrollIntoView) tab.scrollIntoView({block:'nearest', inline:'nearest'});
          }
        });
        each(panels, function (panel) { panel.hidden = panel.getAttribute('data-mc-family-panel') !== value; });
        each(releases, function (panel) { panel.hidden = panel.getAttribute('data-mc-latest-family') !== value; });
        if (remember) { try { localStorage.setItem(key, value); } catch (ignore) {} }
      }
      each(tabs, function (tab, index) {
        tab.addEventListener('click', function (event) {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button > 0) return;
          event.preventDefault();
          activate(tab.getAttribute('data-mc-family'), false, true);
        });
        tab.addEventListener('keydown', function (event) {
          var target = index;
          if (event.key === 'ArrowLeft') target = (index + tabs.length - 1) % tabs.length;
          else if (event.key === 'ArrowRight') target = (index + 1) % tabs.length;
          else if (event.key === 'Home') target = 0;
          else if (event.key === 'End') target = tabs.length - 1;
          else if (event.key !== ' ' && event.key !== 'Enter') return;
          event.preventDefault();
          activate(tabs[target].getAttribute('data-mc-family'), true, true);
        });
      });
      activate(current, false, false);
      root.setAttribute('data-mc-tabs-ready', '1');
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
}());
