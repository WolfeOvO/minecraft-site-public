/* MC repository: independent Ore UI is dark-only; no light variant. */
(function () {
  'use strict';
  const root = document.documentElement;
  try { localStorage.removeItem('ore-theme'); } catch (_) {}
  root.setAttribute('data-ore-theme', 'dark');
  root.style.colorScheme = 'dark';
})();
