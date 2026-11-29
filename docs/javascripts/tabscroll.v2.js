/* 修正 Material tab 行的横向滚动角标显隐。
 *
 * 背景（2026-10-27 用户实测）：iOS 1.1.7 那行「OneDrive / 百度 / 夸克 / 123云盘」
 * 刚好铺满（scrollWidth == clientWidth），右侧却一直挂着一个 opacity:1 的角标，
 * 压住最后一个标签；手指也划不动（可滚动距离 0/几像素，比 Chrome 的触摸阈值还小）。
 * Material 只在个别事件上重算这个状态，details 展开、切 tab、字体回流之后经常留残影。
 *
 * v2（2026-10-28，一页 tab 很多时加载慢）：
 *   - 先**只读**量完所有 tab 行的 scrollWidth/clientWidth，再统一改 hidden。
 *     v1 是「读一个 → 改一个」，每次 hidden 变更都让布局失效，下一页的 scrollWidth
 *     又要整篇重排；167 张卡（2461 个 tab 组）实测能吃掉几十秒主线程。
 *   - 页面滚动不再触发全量重算：只有真正横向滚动 .tabbed-labels 时才处理那一组。
 *   - 收起的 details 里的 tab 组不量（量了也是 0，展开时 toggle 会补）。
 */
(function () {
  if (window.__tabScrollInited) return;
  window.__tabScrollInited = 1;

  function labelsOf(set) {
    return set.querySelector(":scope > .tabbed-labels");
  }

  function folded(el) {
    var d = el.closest ? el.closest("details") : null;
    return !!(d && !d.open);
  }

  function stateOf(set) {
    var labels = labelsOf(set);
    if (!labels) return null;
    if (folded(set)) return null;                 // 收起：不用管，展开时会重算
    return { labels: labels, max: labels.scrollWidth - labels.clientWidth, x: labels.scrollLeft };
  }

  function apply(set, st) {
    var prev = set.querySelector(":scope > .tabbed-control--prev");
    var next = set.querySelector(":scope > .tabbed-control--next");
    var scrollable = st.max > 1;
    if (next) {
      var nh = !(scrollable && st.x < st.max - 1);
      if (next.hidden !== nh) next.hidden = nh;
    }
    if (prev) {
      var ph = !(scrollable && st.x > 1);
      if (prev.hidden !== ph) prev.hidden = ph;
    }
  }

  function runAll() {
    var sets = document.querySelectorAll(".tabbed-set");
    var states = [];                              // 先读
    for (var i = 0; i < sets.length; i += 1) {
      var st = stateOf(sets[i]);
      if (st) states.push([sets[i], st]);
    }
    for (var j = 0; j < states.length; j += 1) apply(states[j][0], states[j][1]);   // 后写
  }

  function runOne(set) {
    var st = stateOf(set);
    if (st) apply(set, st);
  }

  var queued = false;
  function schedule(fn) {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () {
      queued = false;
      (fn || runAll)();
    });
  }

  document.addEventListener("scroll", function (ev) {
    var t = ev.target;
    if (!t || !t.classList || !t.classList.contains("tabbed-labels")) return;   // 页面滚动不管
    var set = t.parentNode;
    if (set && set.classList && set.classList.contains("tabbed-set")) schedule(function () { runOne(set); });
  }, true);
  document.addEventListener("toggle", function () { schedule(); }, true);      // details 展开/收起
  document.addEventListener("click", function () { schedule(); }, true);       // 切 tab
  window.addEventListener("resize", function () { schedule(); });
  window.addEventListener("load", function () { schedule(); });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { schedule(); }).catch(function () {});
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { schedule(); });
  }
  [120, 600, 1800].forEach(function (ms) { setTimeout(function () { schedule(); }, ms); });
})();
