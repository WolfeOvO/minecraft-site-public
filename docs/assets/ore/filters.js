/* Evidence-only major-list filtering. No storage or version-ID rewriting. */
(() => {
  'use strict';
  function init() {
    document.querySelectorAll('[data-ore-filters]').forEach((toolbar) => {
      if (toolbar.dataset.filterReady) return;
      const article = toolbar.closest('article') || toolbar.parentElement;
      const entries = Array.from(article.querySelectorAll('.ore-version-entry'));
      if (!entries.length) return;
      const year = toolbar.querySelector('[data-filter-control="year"]');
      const month = toolbar.querySelector('[data-filter-control="month"]');
      const channel = toolbar.querySelector('[data-filter-control="channel"]');
      const reset = toolbar.querySelector('[data-filter-reset]');
      const status = toolbar.querySelector('[data-filter-status]');
      const empty = article.querySelector('[data-filter-empty]');
      if (!year || !month || !channel || !reset || !status) return;
      const java = toolbar.dataset.filterPlatform === 'java';
      const channelKey = (value) => {
        if (value === 'release') return 'release';
        if (['snapshot', 'beta', 'preview', 'prerelease'].includes(value)) return java ? 'snapshot' : 'test';
        return ['special', 'old'].includes(value) ? value : 'unknown';
      };
      const rows = entries.map((entry) => {
        const value = entry.dataset.filterDate || '';
        const valid = /^(?:\d{4})(?:-(?:0[1-9]|1[0-2]))?(?:-(?:0[1-9]|[12]\d|3[01]))?$/.test(value);
        return {entry, year: valid ? value.slice(0, 4) : '', month: valid && value.length >= 7 ? value.slice(5, 7) : '', channel: channelKey(entry.dataset.filterChannel)};
      });
      function options(select, items, desired) {
        select.replaceChildren();
        items.forEach(([value, label]) => {
          const option = document.createElement('option'); option.value = value; option.textContent = label; select.append(option);
        });
        select.value = items.some(([value]) => value === desired) ? desired : '';
      }
      const years = Array.from(new Set(rows.map((r) => r.year).filter(Boolean))).sort().reverse();
      options(year, [['', '全部年份'], ...years.map((v) => [v, v + ' 年']), ...(rows.some((r) => !r.year) ? [['unknown', '日期未核实']] : [])], '');
      const labels = {'release':'正式版', 'snapshot':'快照', 'test':'测试版', 'special':'特殊版本', 'old':'远古版本', 'unknown':'渠道待核'};
      options(channel, [['', '全部渠道'], ...Object.keys(labels).filter((k) => rows.some((r) => r.channel === k)).map((k) => [k, labels[k]])], '');
      function months(desired) {
        const values = Array.from(new Set(rows.filter((r) => (!year.value || r.year === year.value) && r.month).map((r) => r.month))).sort();
        options(month, [['', '全部月份'], ...values.map((v) => [v, String(Number(v)) + ' 月'])], desired);
        month.disabled = values.length === 0;
      }
      // Associate outline links by actual descendant IDs, without selector interpolation.
      const outlines = Array.from(document.querySelectorAll('[data-heading-id]')).map((link) => ({link, row: rows.find((r) => Array.from(r.entry.querySelectorAll('[id]')).some((n) => n.id === link.dataset.headingId))}));
      function writeURL(replace = false) {
        const url = new URL(location.href);
        [['release-year', year.value], ['release-month', month.value], ['channel', channel.value]].forEach(([key, value]) => value ? url.searchParams.set(key, value) : url.searchParams.delete(key));
        if (url.href !== location.href) history[replace ? 'replaceState' : 'pushState'](null, '', url);
      }
      function clear() { year.value = ''; channel.value = ''; months(''); }
      function apply(write, revealHash) {
        rows.forEach((r) => { r.entry.hidden = !!((year.value && (year.value === 'unknown' ? !!r.year : r.year !== year.value)) || (month.value && r.month !== month.value) || (channel.value && r.channel !== channel.value)); });
        if (revealHash && location.hash) {
          let id;
          try { id = decodeURIComponent(location.hash.slice(1)); } catch (_) { id = ''; }
          const target = document.getElementById(id);
          if (target && rows.some((r) => r.entry.hidden && r.entry.contains(target))) {
            clear(); apply(false, false);
            // Reveal and URL describe the same view; replace this hash entry so
            // Back restores the actual prior filter instead of stale parameters.
            writeURL(true);
            target.scrollIntoView({block:'start'});
            return;
          }
        }
        const groups = Array.from(article.querySelectorAll('[data-filter-group]'));
        groups.forEach((group) => { group.hidden = !Array.from(group.querySelectorAll('.ore-version-entry')).some((entry) => !entry.hidden); });
        article.querySelectorAll('[data-filter-group-heading]').forEach((heading) => {
          const owned = [];
          for (let node = heading.nextElementSibling; node && !/^H[1-4]$/.test(node.tagName); node = node.nextElementSibling) {
            if (node.hasAttribute('data-filter-group')) owned.push(node);
          }
          heading.hidden = owned.length > 0 && owned.every((group) => group.hidden);
        });
        outlines.forEach(({link, row}) => {
          if (row) link.hidden = row.entry.hidden;
          else { const target = document.getElementById(link.dataset.headingId); if (target && target.hasAttribute('data-filter-group-heading')) link.hidden = target.hidden; }
        });
        const count = rows.filter((r) => !r.entry.hidden).length;
        status.textContent = '显示 ' + count + ' / ' + rows.length + ' 个版本';
        if (empty) empty.hidden = count !== 0;
        if (write) writeURL();
      }
      function restore() {
        const params = new URL(location.href).searchParams;
        year.value = Array.from(year.options).some((o) => o.value === params.get('release-year')) ? params.get('release-year') : '';
        months(params.get('release-month') || '');
        const wanted = params.get('channel') || '';
        channel.value = Array.from(channel.options).some((o) => o.value === wanted) ? wanted : '';
        apply(false, true);
      }
      year.addEventListener('change', () => { months(month.value); apply(true, false); });
      month.addEventListener('change', () => apply(true, false));
      channel.addEventListener('change', () => apply(true, false));
      reset.addEventListener('click', () => { clear(); apply(true, false); });
      window.addEventListener('popstate', restore);
      window.addEventListener('hashchange', () => apply(false, true));
      toolbar.dataset.filterReady = 'true';
      restore(); toolbar.hidden = false;
    });
  }
  window.OreVersionFilters = Object.assign(window.OreVersionFilters || {}, {init});
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true}); else init();
  // Material-compatible navigation; idempotence also covers ordinary repeated calls.
  if (typeof document$ !== 'undefined' && document$.subscribe) document$.subscribe(init);
})();
