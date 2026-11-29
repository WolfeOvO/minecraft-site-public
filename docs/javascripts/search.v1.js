/* 站内搜索层（search.v1.js）
 *
 * 为什么自建：Zensical 0.0.74 的主题搜索组件只渲染出一个「查找」按钮，
 * 初始化时把 UI 自己 catch 掉（search.json 与 worker 都请求了，但永远没有输入框），
 * 点放大镜/按钮都没反应。这里直接用构建产物里的 search.json 做一个搜索层，
 * 由 scripts/postbuild.py 注入到每一页（__searchLoader）。
 *
 * 行为：
 *   - 点页头的放大镜（label[for="__search"]）或「查找」按钮打开；
 *   - Ctrl/⌘+K 也能打开，Esc 关闭；
 *   - 首次打开才拉 search.json（约 4.4MB，gzip 后小很多），之后常驻内存；
 *   - 关键词按空白切分，全部命中才收录：标题权重最高，其次路径，最后正文；
 *   - 中文直接按子串匹配，不需要分词。
 */
(function () {
  'use strict';
  if (window.__gameSearch) return;
  window.__gameSearch = 1;

  var script = document.currentScript;
  if (!script) {
    var all = document.getElementsByTagName('script');
    for (var i = all.length - 1; i >= 0; i--) {
      if (/\/javascripts\/search\.v\d+[^/]*\.js$/.test(all[i].src)) { script = all[i]; break; }
    }
  }
  var BASE = script ? script.src.replace(/javascripts\/search\.v\d+[^/]*\.js.*$/, '') : '/gamelib/';
  var INDEX_URL = BASE + 'search.json';

  var index = null;       // [{location, title, text, hay}]
  var loading = null;
  var selected = -1;
  var results = [];
  var root = null, inputEl = null, listEl = null, statusEl = null;

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  function plain(html) {
    var d = document.createElement('div');
    d.innerHTML = html || '';
    return (d.textContent || '').replace(/\s+/g, ' ').trim();
  }

  function css() {
    if (document.getElementById('gs-style')) return;
    var st = document.createElement('style');
    st.id = 'gs-style';
    st.textContent = [
      '.gs{position:fixed;inset:0;z-index:1000;display:none}',
      '.gs.gs--open{display:block}',
      '.gs__backdrop{position:absolute;inset:0;background:rgba(15,18,25,.55);backdrop-filter:blur(2px)}',
      '.gs__panel{position:relative;margin:8vh auto 0;width:min(760px,calc(100vw - 2rem));max-height:78vh;display:flex;flex-direction:column;',
      'background:var(--md-default-bg-color,#fff);color:var(--md-typeset-color,#222);border-radius:.5rem;overflow:hidden;',
      'box-shadow:0 18px 48px rgba(0,0,0,.35);border:1px solid rgba(128,128,128,.22)}',
      '.gs__bar{display:flex;align-items:center;gap:.55rem;padding:.7rem .9rem;border-bottom:1px solid rgba(128,128,128,.22)}',
      '.gs__icon{flex:0 0 auto;width:1.1rem;height:1.1rem;opacity:.6}',
      '.gs__input{flex:1 1 auto;min-width:0;border:0;outline:0;background:transparent;color:inherit;font:inherit;font-size:1rem;padding:.15rem 0}',
      '.gs__close{flex:0 0 auto;border:0;background:transparent;color:inherit;cursor:pointer;font-size:1rem;line-height:1;opacity:.65;padding:.35rem .5rem;border-radius:.25rem}',
      '.gs__close:hover{opacity:1;background:rgba(128,128,128,.14)}',
      '.gs__status{font-size:.75rem;opacity:.65;padding:.45rem .9rem .1rem}',
      '.gs__list{list-style:none;margin:0;padding:.2rem 0 .5rem;overflow:auto;overscroll-behavior:contain}',
      '.gs__item{display:block;padding:.55rem .9rem;cursor:pointer;border-left:3px solid transparent;text-decoration:none;color:inherit}',
      '.gs__item:hover,.gs__item.gs--sel{background:rgba(128,128,128,.12);border-left-color:var(--md-primary-fg-color,#4051b5)}',
      '.gs__title{font-weight:600;font-size:.92rem;line-height:1.35;word-break:break-word}',
      '.gs__path{font-size:.7rem;opacity:.55;margin-top:.12rem;word-break:break-all}',
      '.gs__snippet{font-size:.78rem;opacity:.8;margin-top:.22rem;line-height:1.45;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}',
      '.gs mark{background:rgba(255,208,0,.38);color:inherit;border-radius:.12rem;padding:0 .05rem}',
      '.gs__empty{padding:1.1rem .9rem 1.4rem;font-size:.85rem;opacity:.7}',
      '@media (max-width:600px){.gs__panel{margin:0;width:100vw;max-height:100dvh;height:100dvh;border-radius:0}}'
    ].join('');
    document.head.appendChild(st);
  }

  function build() {
    css();
    root = document.createElement('div');
    root.className = 'gs';
    root.setAttribute('role', 'dialog');
    root.setAttribute('aria-modal', 'true');
    root.setAttribute('aria-label', '站内搜索');
    root.innerHTML =
      '<div class="gs__backdrop" data-gs-close></div>' +
      '<div class="gs__panel" role="document">' +
      '  <div class="gs__bar">' +
      '    <svg class="gs__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.6-3.6"></path></svg>' +
      '    <input class="gs__input" type="search" autocomplete="off" spellcheck="false" placeholder="搜索版本、平台、工具…" aria-label="搜索关键词">' +
      '    <button type="button" class="gs__close" data-gs-close aria-label="关闭搜索" title="关闭（Esc）">✕</button>' +
      '  </div>' +
      '  <div class="gs__status" role="status" aria-live="polite"></div>' +
      '  <ul class="gs__list"></ul>' +
      '</div>';
    document.body.appendChild(root);
    inputEl = root.querySelector('.gs__input');
    listEl = root.querySelector('.gs__list');
    statusEl = root.querySelector('.gs__status');
    root.addEventListener('click', function (e) {
      if (e.target.closest('[data-gs-close]')) close();
    });
    inputEl.addEventListener('input', run);
    inputEl.addEventListener('keydown', onKey);
    listEl.addEventListener('click', function (e) {
      var a = e.target.closest('.gs__item');
      if (a) go(a.getAttribute('data-href'));
    });
  }

  function load() {
    if (index) return Promise.resolve(index);
    if (loading) return loading;
    loading = fetch(INDEX_URL, { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (data) {
        var items = data.items || data.docs || [];
        index = items.map(function (it) {
          var text = plain(it.text);
          var title = plain(it.title);
          return {
            location: it.location || '',
            title: title,
            text: text,
            hay: (title + ' ' + (it.location || '') + ' ' + text).toLowerCase()
          };
        });
        return index;
      })
      .catch(function (err) {
        index = null; loading = null;
        statusEl.textContent = '搜索索引加载失败：' + err.message;
        throw err;
      });
    return loading;
  }

  function score(it, terms) {
    var total = 0;
    for (var i = 0; i < terms.length; i++) {
      var t = terms[i];
      if (it.hay.indexOf(t) === -1) return -1;   // 所有关键词都要命中
      var title = it.title.toLowerCase(), loc = it.location.toLowerCase(), body = it.text.toLowerCase();
      var s = 0;
      if (title.indexOf(t) !== -1) s += title.indexOf(t) === 0 ? 14 : 10;
      if (loc.indexOf(t) !== -1) s += 4;
      var pos = body.indexOf(t);
      if (pos !== -1) { s += 2; if (pos < 200) s += 1; }
      total += s;
    }
    return total;
  }

  function snippet(it, terms) {
    var text = it.text, low = text.toLowerCase(), best = -1;
    for (var i = 0; i < terms.length; i++) {
      var p = low.indexOf(terms[i]);
      if (p !== -1 && (best === -1 || p < best)) best = p;
    }
    if (best === -1) return text.slice(0, 120);
    var start = Math.max(0, best - 55);
    return (start > 0 ? '…' : '') + text.slice(start, start + 140) + (text.length > start + 140 ? '…' : '');
  }

  function mark(text, terms) {
    var out = esc(text);
    terms.forEach(function (t, i) {
      if (!t) return;
      var re = new RegExp(esc(t).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
      out = out.replace(re, function (m) { return '\u0000' + m + '\u0001'; });
    });
    return out.replace(/\u0000/g, '<mark>').replace(/\u0001/g, '</mark>');
  }

  function link(loc) {
    return BASE + String(loc).replace(/^\/+/, '');
  }

  function run() {
    var q = inputEl.value.trim().toLowerCase();
    listEl.innerHTML = '';
    selected = -1;
    if (!q) { statusEl.textContent = index ? '输入关键词开始搜索' : '正在加载搜索索引…'; results = []; return; }
    if (!index) {
      statusEl.textContent = '正在加载搜索索引…';
      load().then(run).catch(function () {});
      return;
    }
    var terms = q.split(/\s+/).filter(Boolean);
    var scored = [];
    for (var i = 0; i < index.length; i++) {
      var s = score(index[i], terms);
      if (s >= 0) scored.push({ it: index[i], s: s });
    }
    scored.sort(function (a, b) { return b.s - a.s; });
    results = scored.slice(0, 40).map(function (x) { return x.it; });
    statusEl.textContent = results.length ? ('找到 ' + scored.length + ' 条，显示前 ' + results.length + ' 条') : '没有匹配结果';
    if (!results.length) {
      listEl.innerHTML = '<li class="gs__empty">换个关键词试试：版本号（1.21.4）、平台（基岩版）、工具（启动器）。</li>';
      return;
    }
    var frag = document.createDocumentFragment();
    results.forEach(function (it) {
      var li = document.createElement('li');
      li.className = 'gs__item';
      li.setAttribute('data-href', link(it.location));
      li.innerHTML = '<div class="gs__title">' + mark(it.title || '(无标题)', terms) + '</div>' +
        '<div class="gs__path">' + esc(link(it.location)) + '</div>' +
        '<div class="gs__snippet">' + mark(snippet(it, terms), terms) + '</div>';
      frag.appendChild(li);
    });
    listEl.appendChild(frag);
  }

  function move(step) {
    var items = listEl.querySelectorAll('.gs__item');
    if (!items.length) return;
    if (selected >= 0 && items[selected]) items[selected].classList.remove('gs--sel');
    selected = (selected + step + items.length) % items.length;
    var el = items[selected];
    el.classList.add('gs--sel');
    el.scrollIntoView({ block: 'nearest' });
  }

  function onKey(e) {
    if (e.key === 'Escape') { close(); return; }
    if (e.key === 'ArrowDown') { e.preventDefault(); move(1); return; }
    if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); return; }
    if (e.key === 'Enter') {
      var items = listEl.querySelectorAll('.gs__item');
      var pick = selected >= 0 ? items[selected] : items[0];
      if (pick) go(pick.getAttribute('data-href'));
    }
  }

  function go(href) { if (href) location.href = href; }

  function killThemeSearchState() {
    // 点放大镜会让主题进入「搜索已打开」状态，但它的对话框内容是空的，
    // 于是挂一个全屏 focus-trap 哨兵（div.focus-visible[data-focus-visible-added]）
    // 把焦点扣住，连我们自己的输入框都 focus 不上。这里把它复位/清掉。
    var cb = document.getElementById('__search');
    if (cb && cb.checked) cb.checked = false;
    var guards = document.querySelectorAll('div.focus-visible[data-focus-visible-added]');
    for (var i = 0; i < guards.length; i++) {
      if (!guards[i].textContent.trim()) guards[i].parentNode.removeChild(guards[i]);
    }
  }

  function focusInput() {
    // 主题自带搜索组件会在点击时初始化并抢焦点（表现为「打开后打不了字」）。
    // 打开后 1s 内反复确认：清哨兵 → focus，直到焦点真的落在输入框上。
    var tries = 0;
    (function tick() {
      if (!root || !root.classList.contains('gs--open')) return;
      if (document.activeElement !== inputEl) {
        killThemeSearchState();
        try { inputEl.focus({ preventScroll: true }); } catch (e) { inputEl.focus(); }
      }
      if (++tries < 10) setTimeout(tick, 100);
    })();
  }

  function open() {
    if (!root) build();
    root.classList.add('gs--open');
    document.documentElement.style.overflow = 'hidden';
    inputEl.value = '';
    listEl.innerHTML = '';
    selected = -1;
    killThemeSearchState();
    run();
    inputEl.focus({ preventScroll: true });
    focusInput();
    if (!index) load().then(function () { if (inputEl.value.trim()) run(); }).catch(function () {});
  }

  function close() {
    if (!root) return;
    root.classList.remove('gs--open');
    document.documentElement.style.overflow = '';
  }

  function bind() {
    // 捕获阶段拦截：必须早于主题自己的监听，否则它会先进入「搜索已打开」状态，
    // 再挂一个空对话框的 focus-trap，把焦点从我们的输入框上抢走。
    document.addEventListener('click', function (e) {
      var t = e.target && e.target.closest
        ? e.target.closest('label[for="__search"], .md-search__button') : null;
      if (!t || (root && root.contains(t))) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      open();
    }, true);

    // 主题的搜索开关（#__search）被其它路径勾上时立刻复位，别让它挂 focus-trap
    document.addEventListener('change', function (e) {
      if (e.target && e.target.id === '__search' && e.target.checked) {
        e.target.checked = false;
        if (root && root.classList.contains('gs--open')) focusInput();
      }
    }, true);

    // 窄屏若页头没有放大镜、「查找」按钮也没有，补一个搜索按钮到页头
    if (!document.querySelector('label[for="__search"]') && !document.querySelector('.md-search__button')) {
      var header = document.querySelector('.md-header__inner, .md-header');
      if (header) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'md-header__button md-icon';
        b.setAttribute('aria-label', '搜索');
        b.setAttribute('title', '搜索（Ctrl+K）');
        b.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.6-3.6"></path></svg>';
        b.addEventListener('click', open);
        header.appendChild(b);
      }
    }

    document.addEventListener('keydown', function (e) {
      var k = (e.key || '').toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === 'k') {
        e.preventDefault(); e.stopImmediatePropagation(); open(); return;
      }
      if (k === '/' && !/^(input|textarea|select)$/i.test((e.target.tagName || '')) && !e.target.isContentEditable) {
        e.preventDefault(); open();
      }
    }, true);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind);
  else bind();
})();
