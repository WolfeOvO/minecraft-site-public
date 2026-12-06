/* Shared progressive motion for 储物间 / 游戏版本库.
 * Minecraft shell follows Spectrollay's Ore UI controls, without replacing any
 * download data or source links. Semantic blocks animate, never inline glyphs.
 */
(function () {
  'use strict';
  if (window.__uxMotion) return;
  var doc = document;
  var media = window.matchMedia('(prefers-reduced-motion: reduce)');
  var userReduced = false;
  try { userReduced = localStorage.getItem('ore-reduce-motion') === '1'; } catch (_) {}
  var root = null, observer = null, mutations = null;
  var scans = new Map(), scanTimer = 0, safetyTimer = 0;
  var bar = null, header = null, maxScroll = 0, measuredAt = 0;
  // Reveal the scrollwrap as one moving unit; its rows still fade independently.
  var SELECTOR = [
    'h1,h2,h3,h4,h5,h6,p,ul>li,ol>li,summary,blockquote,figure,hr,pre',
    'details,.admonition,.md-typeset__scrollwrap,table>thead>tr,table>tbody>tr',
    '.tabbed-labels>label,.md-button,.entry-btn,.button-all,.button-group',
    '.grid.cards>ul>li,.grid>.card,.catalog-entry,.proxy-card,.proxy-live-bar',
    '.md-tags>.md-tag,img'
  ].join(',');
  function reduced() { return media.matches || userReduced; }
  function minecraft() { return doc.body.dataset.game === 'minecraft'; }
  function visible(el) {
    if (el.hidden || el.closest('[hidden],[aria-hidden="true"]')) return false;
    var closed = el.closest('details:not([open])');
    if (closed && el !== closed && !(el.tagName === 'SUMMARY' && el.parentNode === closed)) return false;
    if (!el.getClientRects().length) return false;
    return getComputedStyle(el).visibility !== 'hidden';
  }
  function semantic(el) {
    if (el.closest('.md-nav,.md-footer,.ore-appbar,.ore-drawer,dialog')) return false;
    if (el.tagName === 'IMG' && el.closest('.md-button,.tabbed-labels')) return false;
    if (el.tagName === 'P' && el.closest('li,summary')) return false;
    if (el.tagName === 'P' && !el.textContent.trim() && !el.querySelector('img')) return false;
    // A paragraph that is solely a row of buttons is layout, not another visual item.
    if (el.tagName === 'P' && el.querySelector('.md-button') &&
        !Array.from(el.childNodes).some(function (n) { return n.nodeType === 3 && n.textContent.trim(); })) return false;
    return true;
  }
  function enter(el, index) {
    if (!visible(el)) return;
    el.style.setProperty('--ux-pop-delay', Math.min(index, 7) * 42 + 'ms');
    el.classList.add('ux-pop-in', 'ux-animating');
    if (observer) observer.unobserve(el);
  }
  function releaseVisible() {
    if (!root) return;
    var index = 0;
    root.querySelectorAll('.ux-pop:not(.ux-pop-in)').forEach(function (el) {
      var r = el.getBoundingClientRect();
      if (r.bottom > 44 && r.top < innerHeight && visible(el)) enter(el, index++);
    });
  }
  function scheduleSafety() {
    clearTimeout(safetyTimer);
    safetyTimer = setTimeout(releaseVisible, 1100);
  }
  function connectRoot() {
    var next = doc.querySelector('.md-content__inner') || doc.querySelector('.md-typeset');
    if (!next) return false;
    if (next === root && observer) return true;
    if (observer) observer.disconnect();
    if (mutations) mutations.disconnect();
    root = next;
    observer = new IntersectionObserver(function (entries) {
      var incoming = entries.filter(function (en) { return en.isIntersecting && !en.target.classList.contains('ux-pop-in'); });
      incoming.sort(function (a, b) { return a.target.compareDocumentPosition(b.target) & 2 ? 1 : -1; });
      incoming.forEach(function (en, i) { enter(en.target, i); });
    }, { rootMargin: '0px 0px 24px 0px', threshold: 0 });
    if ('MutationObserver' in window) {
      mutations = new MutationObserver(function (records) {
        records.forEach(function (rec) {
          if (rec.type === 'attributes') queue(rec.target, false);
          else rec.addedNodes.forEach(function (el) {
            if (el.nodeType === 1 && !el.matches('.ux-ripple')) queue(el, false);
          });
        });
      });
      mutations.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ['open', 'hidden'] });
    }
    return true;
  }
  function scan(scope, replay) {
    if (reduced() || !('IntersectionObserver' in window) || !connectRoot()) return;
    scope = scope && root.contains(scope) ? scope : root;
    var elements = [];
    if (scope.matches && scope.matches(SELECTOR)) elements.push(scope);
    scope.querySelectorAll(SELECTOR).forEach(function (el) { elements.push(el); });
    // Read all visibility/layout first; interleaved class writes force a
    // synchronous layout for every next target on long bookmark lists.
    elements = elements.filter(function (el) { return semantic(el) && visible(el); });
    elements.forEach(function (el) {
      if (replay) el.classList.remove('ux-pop-in', 'ux-animating');
      if (el.classList.contains('ux-pop-in')) return;
      el.classList.remove('ux-rev', 'ux-rev-in');
      el.classList.add('ux-pop');
      observer.observe(el);
    });
    scheduleSafety();
  }
  function queue(scope, replay) {
    if (reduced()) return;
    scans.set(scope || doc, !!replay || scans.get(scope || doc) === true);
    if (scanTimer) return;
    scanTimer = setTimeout(function () {
      scanTimer = 0;
      var work = Array.from(scans.entries()); scans.clear();
      work.forEach(function (entry) { scan(entry[0] === doc ? null : entry[0], entry[1]); });
    }, 45);
  }
  function applyMotionPreference() {
    doc.body.classList.toggle('ux-motion-disabled', reduced());
    if (reduced()) {
      if (observer) observer.disconnect();
      doc.querySelectorAll('.ux-pop,.ux-rev').forEach(function (el) {
        el.classList.add('ux-pop-in'); el.classList.remove('ux-animating', 'ux-rev', 'ux-rev-in');
      });
    } else queue(null, false);
    if (bar) bar.hidden = reduced();
  }
  function paint() {
    var h = doc.documentElement, now = Date.now();
    if (!maxScroll || now - measuredAt > 600) {
      maxScroll = h.scrollHeight - h.clientHeight; measuredAt = now;
    }
    var y = window.pageYOffset || h.scrollTop || 0;
    if (bar) bar.style.setProperty('--ux-p', String(maxScroll > 0 ? Math.max(0, Math.min(1, y / maxScroll)) : 0));
    if (!header) header = doc.querySelector('.md-header');
    if (header) header.classList.toggle('ux-scrolled', y > 6);
  }
  function ripple(e) {
    if (reduced() || minecraft()) return; // Ore UI uses its pressed bevel instead of a Material ripple.
    var host = e.target.closest('.md-button,.dl-opts__btn,.md-typeset button,.md-top');
    if (!host) return;
    var r = host.getBoundingClientRect(), size = Math.max(r.width, r.height) * 2;
    var dot = doc.createElement('span'); dot.className = 'ux-ripple';
    dot.style.cssText = 'width:' + size + 'px;height:' + size + 'px;left:' + (e.clientX - r.left - size / 2) + 'px;top:' + (e.clientY - r.top - size / 2) + 'px';
    host.classList.add('ux-ripple-host'); host.appendChild(dot);
    setTimeout(function () { dot.remove(); }, 640);
  }
  function waiting() {
    doc.querySelectorAll('[data-live]').forEach(function (el) {
      if (el.dataset.uxWaiting || el.classList.contains('is-live') || !el.textContent.includes('读取中')) return;
      el.dataset.uxWaiting = '1'; el.classList.add('ux-wait');
      var mo;
      function stop() { el.classList.remove('ux-wait'); if (mo) mo.disconnect(); }
      mo = new MutationObserver(function () { if (!el.textContent.includes('读取中')) stop(); });
      mo.observe(el, { childList: true, characterData: true, subtree: true });
      setTimeout(stop, 20000);
    });
  }
  var icons = {
    menu: '<path d="M4 5h16M4 12h16M4 19h16"/>',
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    settings: '<path d="m9 3-.7 2.3-2 .9L4 5.5 2 9l1.7 1.6v2.8L2 15l2 3.5 2.3-.7 2 .9L9 21h6l.7-2.3 2-.9 2.3.7 2-3.5-1.7-1.6v-2.8L22 9l-2-3.5-2.3.7-2-.9L15 3Z"/><circle cx="12" cy="12" r="3"/>',
    close: '<path d="m6 6 12 12M18 6 6 18"/>',
    outline: '<path d="M9 5h11M9 12h11M9 19h11"/><circle cx="4.5" cy="5" r="1.1"/><circle cx="4.5" cy="12" r="1.1"/><circle cx="4.5" cy="19" r="1.1"/>',
    top: '<circle cx="12" cy="12" r="10"/><path d="m16 12-4-4-4 4M12 16V8"/>'
  };
  function icon(name) { return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter">' + icons[name] + '</svg>'; }
  function button(action, title, glyph) {
    var b = doc.createElement('button'); b.type = 'button'; b.className = 'ore-icon-button';
    b.dataset.oreAction = action; b.setAttribute('aria-label', title); b.title = title; b.innerHTML = icon(glyph); return b;
  }
  /* Spectrollay's drawer/expandable areas use a 600ms transition. Keep native
     modal semantics, but leave the surface open until its exit motion ends. */
  function surfaceMotion(surface, opening) {
    var drawer = surface.classList.contains('ore-drawer');
    var current = surface.open ? getComputedStyle(surface).transform : null;
    var currentOpacity = surface.open ? getComputedStyle(surface).opacity : null;
    if (surface.__oreMotion) { surface.__oreMotion.cancel(); surface.__oreMotion = null; }
    if (opening && !surface.open) surface.showModal();
    if (!surface.open) return;
    if (reduced() || !surface.animate) {
      delete surface.dataset.orePhase;
      if (!opening) surface.close();
      return;
    }
    var away = drawer ? (surface.classList.contains('ore-outline-dialog') ? 'translateX(100%)' : 'translateX(-100%)') : 'translateY(20px)';
    var start = current && current !== 'none' ? current : (opening ? away : 'none');
    var frames = opening
      ? [{ transform: start, opacity: drawer ? 1 : 0 }, { transform: 'none', opacity: 1 }]
      : [{ transform: current || 'none', opacity: currentOpacity || 1 }, { transform: away, opacity: drawer ? 1 : 0 }];
    surface.dataset.orePhase = opening ? 'opening' : 'closing';
    var motion = surface.animate(frames, {
      duration: drawer ? 600 : (opening ? 300 : 260), easing: 'ease', fill: 'both'
    });
    surface.__oreMotion = motion;
    motion.finished.then(function () {
      if (surface.__oreMotion !== motion) return;
      surface.__oreMotion = null;
      if (!opening) surface.close();
      delete surface.dataset.orePhase;
      motion.cancel();
    }).catch(function () {});
  }
  function openSurface(surface) { surfaceMotion(surface, true); }
  function closeSurface(surface) { surfaceMotion(surface, false); }
  function bindSurface(surface) {
    surface.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      e.preventDefault(); e.stopImmediatePropagation(); closeSurface(surface);
    }, true);
    surface.addEventListener('cancel', function (e) { e.preventDefault(); closeSurface(surface); });
    surface.addEventListener('click', function (e) {
      if (e.target !== surface) return;
      var r = surface.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) closeSurface(surface);
    });
  }
  function expandTree(tree, open) {
    function revealExpansion() {
      var drawer = tree.closest('dialog[aria-label="版本库导航"]');
      var row = tree.previousElementSibling;
      if (!open || !drawer || !drawer.open || !row) return;
      var viewport = drawer.getBoundingClientRect(), heading = row.getBoundingClientRect(), content = tree.getBoundingClientRect();
      var top = viewport.top + drawer.clientTop + 8, bottom = viewport.top + drawer.clientTop + drawer.clientHeight - 8;
      var delta = content.bottom - heading.top <= bottom - top ? Math.max(0, content.bottom - bottom) : Math.max(0, heading.top - top);
      if (delta > 0) drawer.scrollBy({ top: delta, behavior: 'instant' });
    }
    var height = tree.hidden ? 0 : tree.getBoundingClientRect().height;
    if (tree.__oreMotion) { tree.__oreMotion.cancel(); tree.__oreMotion = null; }
    tree.hidden = false;
    tree.style.height = 'auto';
    var target = open ? tree.scrollHeight : 0;
    if (reduced() || !tree.animate) { tree.hidden = !open; tree.style.removeProperty('height'); revealExpansion(); return; }
    tree.style.overflow = 'hidden';
    var motion = tree.animate([
      { height: height + 'px', opacity: height ? 1 : 0 },
      { height: target + 'px', opacity: open ? 1 : 0 }
    ], { duration: 600, easing: 'ease', fill: 'both' });
    tree.__oreMotion = motion;
    motion.finished.then(function () {
      if (tree.__oreMotion !== motion) return;
      tree.__oreMotion = null; tree.hidden = !open;
      tree.style.removeProperty('height'); tree.style.removeProperty('overflow'); motion.cancel();
      revealExpansion();
    }).catch(function () {});
  }
  function codeControls() {
    if (!minecraft()) return;
    var article = doc.querySelector('.md-content__inner');
    if (!article) return;
    var selector = '.md-code__button[data-md-type="copy"],.md-clipboard';
    article.querySelectorAll(selector).forEach(function (control) {
      if (control.dataset.oreCopy) return;
      control.dataset.oreCopy = '1';
      control.dataset.oreCopyLabel = '复制';
      control.setAttribute('aria-label', '复制代码');
      control.removeAttribute('title');
      var pre = control.closest('pre');
      if (pre) pre.classList.add('ore-code-block');
    });
    if (article.__oreCopyBound) return;
    article.__oreCopyBound = true;
    var pending = null, pendingAt = 0, resetTimer = 0;
    // Retain the theme's real clipboard implementation and react only to its
    // success notification, never label a failed/denied write as copied.
    article.addEventListener('click', function (e) {
      var control = e.target.closest(selector);
      if (!control) return;
      if (pending && pending !== control) {
        delete pending.dataset.oreCopyState;
        pending.dataset.oreCopyLabel = '复制';
      }
      pending = control; pendingAt = Date.now();
      delete control.dataset.oreCopyState; control.dataset.oreCopyLabel = '复制';
    }, true);
    var status = doc.querySelector('.md-dialog__inner');
    if (status && 'MutationObserver' in window) {
      new MutationObserver(function () {
        if (!pending || Date.now() - pendingAt > 3000) return;
        if (!/已复制|copied/i.test(status.textContent)) return;
        var control = pending; pending = null;
        control.dataset.oreCopyState = 'copied'; control.dataset.oreCopyLabel = '已复制';
        control.setAttribute('aria-label', '已复制代码');
        clearTimeout(resetTimer);
        resetTimer = setTimeout(function () {
          delete control.dataset.oreCopyState; control.dataset.oreCopyLabel = '复制';
          control.setAttribute('aria-label', '复制代码');
        }, 2200);
      }).observe(status, { childList: true, characterData: true, subtree: true });
    }
  }
  var outlineState = null;
  function pageOutline() {
    var article = doc.querySelector('.md-content__inner');
    var supported = minecraft() || doc.body.dataset.game === 'stardew';
    if (outlineState && (outlineState.article !== article || !supported)) {
      outlineState.destroy(); outlineState = null;
    }
    if (!supported || !article || outlineState) return;
    var headings = Array.from(article.querySelectorAll('h2[id],h3[id],h4[id]'));
    if (!headings.length) return;
    var aside = doc.createElement('aside'); aside.className = 'ore-outline-aside';
    aside.setAttribute('aria-label', '页面大纲');
    var panel = doc.createElement('div'); panel.className = 'ore-outline-panel';
    var head = doc.createElement('div'); head.className = 'ore-dialog-head ore-outline-head';
    var title = doc.createElement('strong'); title.textContent = '页面大纲';
    var close = button('close-outline', '关闭页面大纲', 'close');
    head.append(title, close);
    var filterBox = doc.createElement('div'); filterBox.className = 'ore-outline-controls';
    var filter = doc.createElement('input'); filter.type = 'search'; filter.className = 'ore-outline-filter';
    filter.placeholder = '筛选章节或版本号'; filter.setAttribute('aria-label', '筛选页面大纲');
    var count = doc.createElement('small'); count.className = 'ore-outline-count'; count.setAttribute('role', 'status');
    filterBox.append(filter, count);
    var nav = doc.createElement('nav'); nav.setAttribute('aria-label', '本页章节与版本');
    var list = doc.createElement('ul'); list.className = 'ore-outline-list'; nav.appendChild(list);
    panel.append(head, filterBox, nav); aside.appendChild(panel);
    var modal = doc.createElement('dialog'); modal.className = 'ore-drawer ore-outline-dialog';
    modal.setAttribute('aria-label', '页面大纲'); bindSurface(modal);
    var trigger = doc.createElement('button'); trigger.type = 'button'; trigger.className = 'ore-outline-trigger';
    trigger.dataset.oreAction = 'outline'; trigger.setAttribute('aria-expanded', 'false');
    trigger.innerHTML = icon('menu');
    var triggerText = doc.createElement('span'); triggerText.textContent = '页面大纲'; trigger.appendChild(triggerText);
    (doc.querySelector('.md-main__inner') || doc.body).appendChild(aside);
    doc.body.append(modal, trigger); doc.body.classList.add('ore-with-outline');
    // Keep the existing game-page destinations without reserving a left column.
    var pageNav = null;
    if (doc.body.dataset.game === 'stardew' && !doc.body.classList.contains('ore-has-shell')) {
      pageNav = doc.createElement('nav'); pageNav.className = 'sv-outline-pages';
      pageNav.setAttribute('aria-label', '星露谷物语页面');
      var seen = new Set();
      doc.querySelectorAll('.md-nav--primary a[href],.md-tabs a[href]').forEach(function (source) {
        var path = new URL(source.href).pathname;
        if (!/^\/gamelib\/stardew\/(?:android\/|history\/)?$/.test(path) || seen.has(path)) return;
        seen.add(path);
        var link = doc.createElement('a'); link.href = source.href;
        link.textContent = source.textContent.trim().replace(/\s+/g, ' ');
        if (path === location.pathname) link.setAttribute('aria-current', 'page');
        pageNav.appendChild(link);
      });
      (doc.querySelector('.md-main__inner') || article.parentNode).prepend(pageNav);
    }
    var entries = headings.map(function (heading) {
      var copy = heading.cloneNode(true);
      copy.querySelectorAll('.headerlink').forEach(function (el) { el.remove(); });
      var text = copy.textContent.trim().replace(/\s+/g, ' ');
      // File sizes and source comparisons belong in the article, not every TOC row.
      var compact = /^v?\d/.test(text) ? text.split(/\s*·\s*/).slice(0, 2).join(' · ') : text;
      var li = doc.createElement('li'); li.className = 'ore-outline-level-' + heading.tagName.slice(1);
      var a = doc.createElement('a'); a.textContent = compact; a.title = text;
      a.href = '#' + encodeURIComponent(heading.id); a.dataset.headingId = heading.id;
      li.appendChild(a); list.appendChild(li);
      return { heading: heading, link: a, item: li, text: text.toLocaleLowerCase() };
    });
    var active = null, points = [], measured = 0, measureTimer = 0, wide = matchMedia('(min-width: 1200px)');
    function select(entry) {
      if (!entry || entry === active) return;
      if (active) active.link.removeAttribute('aria-current');
      entry.link.setAttribute('aria-current', 'location'); active = entry;
      if (!entry.item.hidden && panel.getClientRects().length) {
        var area = nav.getBoundingClientRect(), row = entry.link.getBoundingClientRect();
        if (row.top < area.top + 8 || row.bottom > area.bottom - 8) {
          nav.scrollTop += row.top - area.top - nav.clientHeight / 2 + row.height / 2;
        }
      }
    }
    function measure() {
      measured = Date.now();
      points = entries.filter(function (entry) { return visible(entry.heading); }).map(function (entry) {
        var node = entry.heading, y = 0;
        while (node) { y += node.offsetTop || 0; node = node.offsetParent; }
        return { entry: entry, y: y };
      }).sort(function (a, b) { return a.y - b.y; });
    }
    function update() {
      if (!measured || Date.now() - measured > 800) measure();
      if (!points.length) return;
      var anchor = points[0].entry.heading;
      var anchorInset = parseFloat(getComputedStyle(anchor).scrollMarginTop) || 0;
      var y = scrollY + Math.max(116, anchorInset + 8), chosen = points[0].entry;
      for (var i = 0; i < points.length; i++) {
        if (points[i].y > y) break;
        chosen = points[i].entry;
      }
      select(chosen);
    }
    function queueMeasure() {
      measured = 0;
      clearTimeout(measureTimer);
      measureTimer = setTimeout(function () { measure(); update(); }, 120);
    }
    function relocate() {
      if (wide.matches) {
        if (modal.open) {
          if (modal.__oreMotion) { modal.__oreMotion.cancel(); modal.__oreMotion = null; }
          modal.close(); delete modal.dataset.orePhase;
        }
        aside.appendChild(panel);
      } else modal.appendChild(panel);
      queueMeasure();
    }
    trigger.addEventListener('click', function () { relocate(); openSurface(modal); trigger.setAttribute('aria-expanded', 'true'); });
    close.addEventListener('click', function () { closeSurface(modal); });
    modal.addEventListener('close', function () { trigger.setAttribute('aria-expanded', 'false'); });
    filter.addEventListener('input', function () {
      var terms = filter.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean), n = 0;
      entries.forEach(function (entry) {
        entry.item.hidden = !terms.every(function (term) { return entry.text.includes(term); });
        if (!entry.item.hidden) n++;
      });
      count.textContent = n + ' / ' + entries.length + ' 个章节或版本';
    });
    count.textContent = entries.length + ' 个章节或版本';
    list.addEventListener('click', function (e) {
      var link = e.target.closest('a[data-heading-id]');
      if (!link) return;
      var entry = entries.find(function (en) { return en.link === link; });
      if (!entry) return;
      e.preventDefault();
      var chain = [], parent = entry.heading.parentElement;
      while (parent && parent !== article) { chain.unshift(parent); parent = parent.parentElement; }
      chain.forEach(function (el) {
        if (el.tagName === 'DETAILS') el.open = true;
        if (el.classList.contains('tabbed-block')) {
          var content = el.parentElement, set = content.parentElement;
          var idx = Array.from(content.children).indexOf(el);
          var input = set.querySelectorAll(':scope > input')[idx];
          if (input && !input.checked) { input.checked = true; input.dispatchEvent(new Event('change', { bubbles: true })); }
        }
      });
      // Restore any pending semantic heading before calculating its anchor position.
      entry.heading.classList.add('ux-pop-in'); entry.heading.classList.remove('ux-animating');
      select(entry);
      history.replaceState(history.state, '', '#' + encodeURIComponent(entry.heading.id));
      entry.heading.scrollIntoView({ behavior: reduced() ? 'instant' : 'smooth', block: 'start' });
      if (modal.open) closeSurface(modal);
      queueMeasure();
    });
    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', queueMeasure, { passive: true });
    window.addEventListener('load', queueMeasure, { once: true });
    doc.addEventListener('toggle', queueMeasure, true);
    function tabChanged(e) { if (e.target.matches('.tabbed-set > input')) queueMeasure(); }
    function headingAnimated(e) { if (e.target.matches('h2,h3,h4')) queueMeasure(); }
    doc.addEventListener('change', tabChanged, true);
    article.addEventListener('animationend', headingAnimated, true);
    if (wide.addEventListener) wide.addEventListener('change', relocate);
    outlineState = { article: article, destroy: function () {
      clearTimeout(measureTimer);
      window.removeEventListener('scroll', update);
      window.removeEventListener('resize', queueMeasure);
      window.removeEventListener('load', queueMeasure);
      doc.removeEventListener('toggle', queueMeasure, true);
      doc.removeEventListener('change', tabChanged, true);
      article.removeEventListener('animationend', headingAnimated, true);
      if (wide.removeEventListener) wide.removeEventListener('change', relocate);
      if (modal.__oreMotion) modal.__oreMotion.cancel();
      if (modal.open) modal.close();
      aside.remove(); modal.remove(); trigger.remove(); if (pageNav) pageNav.remove();
      doc.body.classList.remove('ore-with-outline');
    } };
    relocate(); update();
  }
  // Unify the page outline and back-to-top controls into the Ore app bar so
  // every game page carries the same two tools as the Minecraft Ore shell.
  function unifyToolbar() {
    var bar = doc.querySelector('.ore-appbar'); if (!bar) return;
    var menu = bar.querySelector('[data-ore-action="menu"]');
    var tools = bar.querySelector('.ore-app-tools');
    var trigger = doc.querySelector('.ore-outline-trigger');
    if (trigger && menu && trigger.parentNode !== bar) {
      trigger.classList.add('ore-icon-button');
      while (trigger.firstChild) trigger.removeChild(trigger.firstChild);
      trigger.innerHTML = icon('outline');
      trigger.setAttribute('aria-label', '页面大纲'); trigger.title = '页面大纲';
      if (menu.nextSibling) bar.insertBefore(trigger, menu.nextSibling); else bar.appendChild(trigger);
    }
    Array.prototype.forEach.call(doc.querySelectorAll('.md-top'), function (el) { el.hidden = true; el.setAttribute('aria-hidden', 'true'); });
    if (!tools || tools.querySelector('.ore-top')) return;
    var top = button('top', '回到页面顶部', 'top');
    top.className = 'ore-top ore-icon-button'; top.setAttribute('aria-label', '回到页面顶部');
    top.addEventListener('click', function (event) {
      event.preventDefault();
      window.scrollTo({ top: 0, behavior: reduced() ? 'instant' : 'smooth' });
    });
    tools.insertBefore(top, tools.firstChild);
    function syncTop() { top.setAttribute('aria-disabled', scrollY < 8 ? 'true' : 'false'); }
    window.addEventListener('scroll', syncTop, { passive: true }); syncTop();
  }
  function shell() {
    var stardew = doc.body.dataset.game === 'stardew';
    if ((!minecraft() && !stardew) || doc.querySelector('.ore-appbar')) return;
    var gameName = stardew ? '星露谷物语' : 'Minecraft';
    var h = doc.querySelector('.md-header'), nav = doc.querySelector('.md-nav--primary > .md-nav__list');
    if (!h || !nav) return;
    var base = '/gamelib/';
    var logo = doc.querySelector('.md-header__button.md-logo img');
    var app = doc.createElement('nav'); app.className = 'ore-appbar'; app.setAttribute('aria-label', gameName + ' 应用栏');
    var menu = button('menu', '打开导航', 'menu'); menu.setAttribute('aria-expanded', 'false');
    var brand = doc.createElement('a'); brand.className = 'ore-brand'; brand.href = base; brand.setAttribute('aria-label', '游戏版本库首页');
    if (logo) { var image = doc.createElement('img'); image.src = logo.src; image.alt = ''; brand.appendChild(image); }
    var label = doc.createElement('span'); label.textContent = '游戏版本库'; brand.appendChild(label);
    var tools = doc.createElement('div'); tools.className = 'ore-app-tools';
    var search = button('search', '搜索 ' + gameName + ' 版本', 'search');
    var settings = button('settings', '显示设置', 'settings'); tools.append(search, settings); app.append(menu, brand, tools);
    var drawer = doc.createElement('dialog'); drawer.className = 'ore-drawer'; drawer.setAttribute('aria-label', '版本库导航');
    var drawerHead = doc.createElement('div'); drawerHead.className = 'ore-dialog-head';
    var drawerTitle = doc.createElement('strong'); drawerTitle.textContent = '导航';
    var drawerClose = button('close', '关闭导航', 'close'); drawerHead.append(drawerTitle, drawerClose); drawer.appendChild(drawerHead);
    function listFrom(source) {
      var ul = doc.createElement('ul'); ul.className = 'ore-tree';
      Array.from(source.children).forEach(function (li) {
        if (li.tagName !== 'LI') return;
        var navChild = Array.from(li.children).find(function (el) { return el.tagName === 'NAV'; });
        var sourceList = navChild && navChild.querySelector(':scope > .md-nav__list');
        var link = li.querySelector(':scope > a.md-nav__link, :scope > .md-nav__container > a');
        var title = link || li.querySelector(':scope > label.md-nav__link, :scope > .md-nav__container > label');
        if (!title) return;
        var textEl = title.querySelector('.md-ellipsis') || title;
        var text = textEl.textContent.trim().replace(/\s+/g, ' ');
        var item = doc.createElement('li'), row = doc.createElement('div'); row.className = 'ore-navrow';
        if (link) {
          var a = doc.createElement('a'); a.textContent = text; a.href = link.href;
          if (new URL(a.href).pathname.replace(/\/$/, '') === location.pathname.replace(/\/$/, '')) a.setAttribute('aria-current', 'page');
          row.appendChild(a);
        } else { var span = doc.createElement('span'); span.textContent = text; row.appendChild(span); }
        item.appendChild(row);
        if (sourceList) {
          var children = listFrom(sourceList); children.hidden = true;
          var toggle = doc.createElement('button'); toggle.type = 'button'; toggle.className = 'ore-tree-toggle';
          toggle.textContent = '+'; toggle.setAttribute('aria-label', '展开 ' + text); toggle.setAttribute('aria-expanded', 'false');
          toggle.addEventListener('click', function () {
            var open = toggle.getAttribute('aria-expanded') !== 'true';
            toggle.textContent = open ? '−' : '+';
            toggle.setAttribute('aria-expanded', String(open));
            toggle.setAttribute('aria-label', (open ? '收起 ' : '展开 ') + text);
            expandTree(children, open);
          });
          row.appendChild(toggle); item.appendChild(children);
        }
        ul.appendChild(item);
      });
      return ul;
    }
    // A game drawer owns only that game's existing source branch. Never fall
    // back to the entire site tree if a page's source branch is absent.
    var gamePath = base + (stardew ? 'stardew/' : 'minecraft/');
    var gameBranch = Array.from(nav.children).find(function (li) {
      var link = li.querySelector(':scope > a.md-nav__link, :scope > .md-nav__container > a');
      return link && new URL(link.href).pathname.replace(/\/$/, '') === gamePath.replace(/\/$/, '');
    });
    drawer.appendChild(listFrom({ children: gameBranch ? [gameBranch] : [] }));
    doc.body.appendChild(drawer); bindSurface(drawer);
    menu.addEventListener('click', function () { openSurface(drawer); menu.setAttribute('aria-expanded', 'true'); });
    drawerClose.addEventListener('click', function () { closeSurface(drawer); });
    drawer.addEventListener('close', function () { menu.setAttribute('aria-expanded', 'false'); });
    var dialog = doc.createElement('dialog'); dialog.className = 'ore-dialog'; dialog.setAttribute('aria-label', '版本库工具'); doc.body.appendChild(dialog); bindSurface(dialog);
    var indexPromise = null;
    function dialogBody(title) {
      dialog.replaceChildren(); var head = doc.createElement('div'); head.className = 'ore-dialog-head';
      var t = doc.createElement('strong'); t.textContent = title; var close = button('close', '关闭', 'close');
      close.addEventListener('click', function () { closeSurface(dialog); }); head.append(t, close); dialog.appendChild(head);
      var body = doc.createElement('div'); body.className = 'ore-dialog-body'; dialog.appendChild(body); return body;
    }
    search.addEventListener('click', function () {
      var body = dialogBody('搜索 ' + gameName + ' 版本');
      var input = doc.createElement('input'); input.type = 'search'; input.placeholder = stardew ? '星露谷版本、Android、版本记录…' : '游戏版本、平台、模组加载器…'; input.setAttribute('aria-label', '搜索版本库');
      var status = doc.createElement('p'); status.className = 'ore-search-status'; status.setAttribute('role', 'status'); status.textContent = '正在读取版本索引…';
      var results = doc.createElement('ul'); results.className = 'ore-search-results';
      body.append(input, status, results); openSurface(dialog); input.focus();
      if (!indexPromise) indexPromise = fetch(base + (stardew ? 'search/stardew-index.json' : 'search/ore-index.json')).then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); }).catch(function (e) { indexPromise = null; throw e; });
      indexPromise.then(function (entries) {
        function run() {
          var terms = input.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
          results.replaceChildren();
          if (!terms.length) { status.textContent = '输入名称或版本号；索引含 ' + entries.length + ' 个页面。'; return; }
          var found = entries.filter(function (en) { var hay = (en.title + ' ' + en.location).toLocaleLowerCase(); return terms.every(function (term) { return hay.includes(term); }); });
          status.textContent = found.length ? '找到 ' + found.length + ' 个页面，显示前 40 项。' : '没有找到匹配的版本。';
          found.slice(0, 40).forEach(function (en) {
            var li = doc.createElement('li'), a = doc.createElement('a'), small = doc.createElement('small');
            a.href = base + en.location; a.textContent = en.title; small.textContent = en.location;
            li.append(a, small); results.appendChild(li);
          });
        }
        input.addEventListener('input', run); run();
      }).catch(function () { status.textContent = '版本索引读取失败，请稍后重试。'; });
    });
    settings.addEventListener('click', function () {
      var body = dialogBody('显示设置');
      var description = doc.createElement('p'); description.textContent = stardew ? '星露谷页面保留木框与纸面样式。' : 'Minecraft 页面采用 Ore UI 灰色工作区；其它游戏保留各自主题。';
      var setting = doc.createElement('label'); setting.className = 'ore-setting-row';
      var check = doc.createElement('input'); check.type = 'checkbox'; check.checked = userReduced;
      var text = doc.createElement('span'); text.textContent = '减少动态效果'; setting.append(text, check);
      check.addEventListener('change', function () {
        userReduced = check.checked; try { localStorage.setItem('ore-reduce-motion', userReduced ? '1' : '0'); } catch (_) {}
        applyMotionPreference();
      });
      var note = doc.createElement('small'); note.textContent = '同时遵循系统“减少动态效果”设置。'; body.append(description, setting, note); openSurface(dialog);
    });
    h.appendChild(app); doc.body.classList.add('ore-has-shell');
    if (stardew) {
      // Win before the old document-level search shortcut without changing the
      // search behavior of Minecraft or the ordinary Zensical pages.
      window.addEventListener('keydown', function (e) {
        if (doc.body.dataset.game !== 'stardew') return;
        var key = (e.key || '').toLowerCase();
        var editable = /^(input|textarea|select)$/i.test(e.target.tagName || '') || e.target.isContentEditable;
        if (((e.ctrlKey || e.metaKey) && key === 'k') || (key === '/' && !editable)) {
          e.preventDefault(); e.stopImmediatePropagation(); search.click();
        }
      }, true);
    }
  }
  function init() {
    shell(); pageOutline(); unifyToolbar(); codeControls();
    bar = doc.querySelector('.ux-progress') || doc.createElement('div'); bar.className = 'ux-progress'; bar.setAttribute('aria-hidden', 'true');
    if (!bar.parentNode) doc.body.appendChild(bar);
    applyMotionPreference(); paint(); scan(); waiting();
    window.addEventListener('scroll', function () { paint(); scheduleSafety(); }, { passive: true });
    window.addEventListener('resize', function () { measuredAt = 0; paint(); queue(null, false); }, { passive: true });
    doc.addEventListener('pointerdown', ripple, { passive: true });
    doc.addEventListener('animationend', function (e) {
      if (e.animationName === 'uxSemanticPop' || e.animationName === 'oreUiPopIn') e.target.classList.remove('ux-animating');
    }, true);
    doc.addEventListener('toggle', function (e) { if (e.target.tagName === 'DETAILS' && e.target.open) queue(e.target, true); }, true);
    doc.addEventListener('change', function (e) {
      if (!e.target.matches('.tabbed-set > input')) return;
      setTimeout(function () {
        var content = e.target.parentElement.querySelector(':scope > .tabbed-content');
        if (content) queue(content, true);
      }, 35);
    }, true);
    if (media.addEventListener) media.addEventListener('change', applyMotionPreference);
    if (window.document$ && typeof window.document$.subscribe === 'function') window.document$.subscribe(function () { shell(); pageOutline(); unifyToolbar(); codeControls(); queue(null, false); waiting(); });
    setTimeout(function () { codeControls(); queue(null, false); waiting(); }, 1400);
    window.__uxMotion = { version: 3, scan: function () { queue(null, false); } };
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', init, { once: true }); else init();
})();

/* Stardew reference theme initializer; preserves native documentation behavior.
 * Material/Zensical's native navigation, search, tabs, details and anchors stay intact.
 * No fetch, download handler, synthetic versions, copied game art or new data model.
 */
(function () {
  'use strict';
  window.initStardewReference = function initStardewReference() {
    if (!document.body.matches('body[data-game="stardew"]')) return;
    var article = document.querySelector('.md-content__inner');
    if (!article || article.dataset.svReference === '1') return;
    article.dataset.svReference = '1';
    var heading = article.querySelector(':scope > h1');
    if (!heading) return;
    // Wrap original nodes, never clone or regenerate tabs, links, ids or counters.
    var intro = document.createElement('div');
    intro.className = 'sv-reference-intro';
    heading.after(intro);
    while (intro.nextSibling && !(intro.nextSibling.nodeType === 1 && intro.nextSibling.tagName === 'H2')) {
      intro.appendChild(intro.nextSibling);
    }
    var panels = document.createElement('div');
    panels.className = 'sv-reference-panels';
    intro.after(panels);
    var section = null;
    while (panels.nextSibling) {
      var node = panels.nextSibling;
      if (node.nodeType === 1 && node.tagName === 'H2') {
        section = document.createElement('section');
        section.className = 'sv-reference-section';
        if (node.id) section.setAttribute('aria-labelledby', node.id);
        panels.appendChild(section);
      }
      if (section) section.appendChild(node);
      else { panels.appendChild(node); }
    }
    // Actual existing page shape, not a synthetic page mode or version count.
    var kind = /\/download\/stardew\//.test(location.pathname) ? 'download' : /\/history\//.test(location.pathname) ? 'history' : /\/android\//.test(location.pathname) ? 'android' : 'overview';
    article.dataset.svPage = kind;
    // Native label/radio relationship remains authoritative. This class only paints
    // the active bevel, including arbitrary numbers of nested Material tab sets.
    function paintTabs() {
      article.querySelectorAll('.tabbed-labels > label[for]').forEach(function (label) {
        var input = document.getElementById(label.htmlFor);
        label.classList.toggle('sv-tab-selected', !!(input && input.checked));
      });
    }
    paintTabs();
    article.addEventListener('change', function (event) {
      if (event.target.matches('.tabbed-set > input[type="radio"]')) paintTabs();
    });
    var outline = document.querySelector('.md-sidebar--secondary');
    if (outline && !outline.dataset.svBound) {
      outline.dataset.svBound = '1';
      outline.addEventListener('click', function (event) {
        if (!event.target.closest('a[href*="#"]')) return;
        var toggle = document.getElementById('__toc');
        if (toggle && toggle.checked) {
          toggle.checked = false;
          toggle.dispatchEvent(new Event('change', { bubbles: true }));
        }
      });
    }
  };
  function mount() {
    window.initStardewReference();
    if (window.__uxMotion) { window.__uxMotion.initTheme = window.initStardewReference; if (document.body.dataset.game === 'stardew') window.__uxMotion.scan(); }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, { once: true }); else mount();
  if (window.document$ && typeof window.document$.subscribe === 'function') window.document$.subscribe(mount);
})();

/* Inline-link underline replay. Delegated, so dynamic article links work too. */
(function () {
  'use strict';
  if (window.__uxLinkUnderline) return;
  window.__uxLinkUnderline = 1;
  var doc = document;
  var media = window.matchMedia('(prefers-reduced-motion: reduce)');
  var active = new Map();
  var excluded = [
    '.md-button,.mc-button,.gh-mirror,.headerlink,.md-tag,.md-nav__link,.entry-btn',
    '.dl-opts,.tabbed-labels,.md-nav,.md-tags,.md-footer',
    '.grid.cards,.catalog-list,.catalog-entry,.proxy-card,.entry-actions,.related-links',
    '.ore-outline,.ore-drawer,.ore-appbar,.sv-outline-pages,dialog',
    '[role="button"],[role="tab"],button'
  ].join(',');
  function reduced() {
    return media.matches || (doc.body && doc.body.classList.contains('ux-motion-disabled'));
  }
  function linkFor(target) {
    var a = target && target.closest ? target.closest('a[href]') : null;
    if (!a || !a.closest('.md-content__inner') || a.closest(excluded)) return null;
    if (!a.textContent.trim() || a.getAttribute('aria-disabled') === 'true') return null;
    return a;
  }
  function stop(a) {
    var state = active.get(a);
    if (!state) return;
    if (state.timer) clearTimeout(state.timer);
    active.delete(a);
    if (state.animation) state.animation.cancel();
    a.classList.remove('ux-link-drawing');
  }
  function replay(a) {
    if (!a) return;
    stop(a);
    a.classList.add('ux-link-drawing');
    var state = { animation: null, timer: 0 };
    active.set(a, state);
    if (reduced() || typeof a.animate !== 'function') return;
    state.animation = a.animate([
      { backgroundSize: '0% 1px' },
      { backgroundSize: '100% 1px' }
    ], { duration: 280, easing: 'cubic-bezier(.22,.72,.28,1)', fill: 'none' });
    state.animation.onfinish = function () {
      if (active.get(a) !== state) return;
      state.animation = null;
      // Touch/programmatic activations must not leave a perpetual custom line.
      state.timer = setTimeout(function () {
        if (doc.activeElement !== a && !a.matches(':hover')) stop(a);
      }, 450);
    };
  }
  doc.addEventListener('pointerover', function (event) {
    if (event.pointerType === 'touch') return;
    var a = linkFor(event.target);
    if (a && (!event.relatedTarget || !a.contains(event.relatedTarget))) replay(a);
  }, true);
  doc.addEventListener('pointerout', function (event) {
    var a = linkFor(event.target);
    if (a && (!event.relatedTarget || !a.contains(event.relatedTarget)) && doc.activeElement !== a) stop(a);
  }, true);
  doc.addEventListener('pointerdown', function (event) {
    if (event.button === 0 || event.button === 1) replay(linkFor(event.target));
  }, true);
  doc.addEventListener('focusin', function (event) { replay(linkFor(event.target)); }, true);
  doc.addEventListener('focusout', function (event) {
    var a = linkFor(event.target);
    if (a && !a.matches(':hover')) stop(a);
  }, true);
  doc.addEventListener('keydown', function (event) {
    if (event.key === 'Enter' && !event.repeat) replay(linkFor(event.target));
  }, true);
  doc.addEventListener('click', function (event) {
    // Keyboard and programmatic .click(), never prevent/stop the native action.
    if (event.detail === 0) replay(linkFor(event.target));
  }, true);
  function clear() { Array.from(active.keys()).forEach(stop); }
  if (media.addEventListener) media.addEventListener('change', clear);
  else if (media.addListener) media.addListener(clear);
  window.addEventListener('pagehide', clear);
  doc.addEventListener('visibilitychange', function () { if (doc.hidden) clear(); });
  if (window.document$ && typeof window.document$.subscribe === 'function') window.document$.subscribe(clear);
  function watchPreference() {
    if (doc.body && typeof MutationObserver === 'function') {
      new MutationObserver(function () { if (reduced()) clear(); }).observe(doc.body, { attributes: true, attributeFilter: ['class'] });
    }
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', watchPreference, { once: true });
  else watchPreference();
})();

/* Complete the pre-paint game boot only after both game initializers ran. */
(function () {
  'use strict';
  function reveal() {
    var root = document.documentElement;
    if (root.dataset.oreBoot !== 'pending') return;
    var body = document.body;
    var game = body && body.dataset.game;
    var ready = body && body.classList.contains('ore-has-shell') && document.querySelector('.ore-appbar');
    if (game === 'stardew') ready = ready && document.querySelector('.md-content__inner[data-sv-reference="1"]');
    if (ready && window.__oreReveal) window.__oreReveal('ready');
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', reveal, { once: true });
  else reveal();
})();



/* Native Zensical search: keep official index, UI and event handling.
 * Its compiled filter headings use opacity .5, failing on the real dark surface.
 * Scope the repair to the official search ShadowRoot, never arbitrary roots. */
(function () {
  'use strict';
  var marker = 'data-wolfe-native-search-contrast';
  function apply(root) {
    if (!root || root.querySelector('style[' + marker + ']')) return;
    var source = Array.from(root.querySelectorAll('style')).find(function (s) {
      return s.textContent.indexOf('--color-foreground') >= 0 && s.textContent.indexOf('.X{margin:4px 0 0;opacity:.5}') >= 0;
    });
    if (!source) return;
    var style = document.createElement('style');
    style.setAttribute(marker, '');
    style.textContent = '.r h3,.r h4{opacity:1!important;color:rgb(var(--color-foreground))}';
    root.appendChild(style);
  }
  function scan() {
    Array.from(document.body.children).forEach(function (el) { if (el.shadowRoot) apply(el.shadowRoot); });
  }
  function init() {
    scan();
    new MutationObserver(scan).observe(document.body, {childList:true});
    document.addEventListener('click', function (event) {
      if (event.target.closest && event.target.closest('.md-search__button,label[for="__search"]')) scan();
    }, true);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true});
  else init();
})();
