/* 修正 Material tab 行的横向滚动：角标状态 + 「从角标上起手拖不动」的死区。
 *
 * 背景（2026-10-29 用户报「有些时候版本库的 tab 划不到头」）：
 *   1. 右侧角标 `.tabbed-control--next` 的按钮（18×18px）压在最后一个标签上，
 *      手指从这个位置起手横拖时手势被按钮吃掉 —— 实测 scrollLeft 完全不动
 *      （偶尔还被拉回 0）。手机右手拇指习惯从屏幕右侧起手，于是「怎么划都到不了头」。
 *   2. 行内标签溢出时没有末端留白（Material 的 :after 只在 `.md-content__inner > .tabbed-set`
 *      生效，卡片里的 tab 是嵌套的），角标始终压住最后一个标签的字，看着像被裁断。
 *   3. v2 的判定是「离最右 >1px 才显示角标」，亚像素滚动会留残影。
 *
 * v3：
 *   - 事件委托接管角标上的触摸：位移 >6px 就按手指位移写 scrollLeft（死区变回可拖），
 *     <6px 仍算点击交给 Material；拖动结束后吞掉那次 click，避免跳两次。
 *   - 溢出的行加 `md-tabs--flow`，CSS 用 ::after 在末端留 1.4rem，角标只压留白。
 *   - 角标显隐按 2px 容差；刷新后补算一拍，避免 Material 晚注册的 handler 覆盖结论。
 *   - 点选标签后把它整块滚进视野，选中的 tab 不会只露半截。
 *   - 性能：全量量测只在 toggle/resize/load/click 时做（refresh），滚动时只对已缓存的
 *     可见行读 scrollLeft（paint），不会每帧读上千个 clientWidth。
 */
(function () {
  if (window.__tabScrollInited3) return;
  window.__tabScrollInited3 = 1;

  var FLOW = "md-tabs--flow";
  var END = 2;     // 离最右 2px 内算「到头」
  var EDGE = 8;    // 标签滚进视野时留的边距

  var rows = [];   // [{set, labels, max}]，只装可见且量得出来的行

  function folded(el) {
    var d = el.closest ? el.closest("details") : null;
    return !!(d && !d.open);
  }

  function hidden(ctl, hide) {
    if (ctl && ctl.hidden !== hide) ctl.hidden = hide;
  }

  // 只读 scrollLeft，写角标显隐（滚动路径，必须便宜）
  function paint() {
    for (var i = 0; i < rows.length; i += 1) {
      var r = rows[i];
      var x = r.labels.scrollLeft;
      var next = r.set.querySelector(":scope > .tabbed-control--next");
      var prev = r.set.querySelector(":scope > .tabbed-control--prev");
      hidden(next, !(r.max && x < r.max - END));
      hidden(prev, !(r.max && x > END));
    }
  }

  // 全量量测（toggle / resize / load / click 时调用）
  function refresh() {
    var sets = document.querySelectorAll(".tabbed-set");
    var next = [];
    var i, set, labels, overflow, changed = false;

    for (i = 0; i < sets.length; i += 1) {
      set = sets[i];
      labels = set.querySelector(":scope > .tabbed-labels");
      if (!labels || !labels.clientWidth) continue;   // 隐藏面板
      if (folded(set)) continue;                      // 收起的卡片，展开时会再算
      overflow = labels.scrollWidth - labels.clientWidth;
      if (overflow > 1 && !set.classList.contains(FLOW)) {
        set.classList.add(FLOW);                      // 末端留白
        changed = true;
      }
      next.push([set, labels]);
    }
    // 刚加类的行要重新量（只读这几行，触发一次布局）
    if (changed) {
      for (i = 0; i < next.length; i += 1) next[i][1].scrollWidth;
    }
    rows = [];
    for (i = 0; i < next.length; i += 1) {
      set = next[i][0];
      labels = next[i][1];
      overflow = labels.scrollWidth - labels.clientWidth;
      rows.push({ set: set, labels: labels, max: overflow > END ? overflow : 0 });
    }
    paint();
  }

  var queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () {
      queued = false;
      refresh();
      // Material 的 scroll 处理器比我们晚注册，可能把 hidden 写回去；补一拍
      requestAnimationFrame(paint);
    });
  }

  var scrollRaf = false;
  document.addEventListener("scroll", function (ev) {
    var t = ev.target;
    if (!t || !t.classList || !t.classList.contains("tabbed-labels")) return;
    if (scrollRaf) return;
    scrollRaf = true;
    requestAnimationFrame(function () { scrollRaf = false; paint(); });
  }, true);

  document.addEventListener("toggle", schedule, true);
  window.addEventListener("resize", schedule);
  window.addEventListener("load", schedule);
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(schedule).catch(function () {});
  }
  if ("onscrollend" in window) {
    document.addEventListener("scrollend", function (ev) {
      var t = ev.target;
      if (t && t.classList && t.classList.contains("tabbed-labels")) schedule();
    }, true);
  }

  // ---------------------------------------------------------------- 角标拖动
  // Material 把角标里的 <button> 当点击目标，手指按在上面横拖时手势被吞掉。
  // 这里自己接管：位移超过 6px 就按手指位移写 scrollLeft；否则留给按钮的 click。
  var drag = null;

  document.addEventListener("touchstart", function (ev) {
    if (ev.touches.length !== 1) return;
    var ctl = ev.target.closest ? ev.target.closest(".tabbed-control") : null;
    if (!ctl || !ctl.parentNode || !ctl.parentNode.classList) return;
    if (!ctl.parentNode.classList.contains("tabbed-set")) return;
    var labels = ctl.parentNode.querySelector(":scope > .tabbed-labels");
    if (!labels) return;
    drag = { ctl: ctl, labels: labels, x0: ev.touches[0].clientX, sl: labels.scrollLeft, moved: false };
  }, { capture: true, passive: true });

  document.addEventListener("touchmove", function (ev) {
    if (!drag) return;
    var dx = ev.touches[0].clientX - drag.x0;
    if (!drag.moved && Math.abs(dx) > 6) drag.moved = true;
    if (!drag.moved) return;
    drag.labels.scrollLeft = drag.sl - dx;
    if (ev.cancelable) ev.preventDefault();
  }, { capture: true, passive: false });

  document.addEventListener("touchend", function () {
    if (!drag) return;
    var d = drag;
    drag = null;
    if (!d.moved) return;
    d.ctl.setAttribute("data-ts-drag", "1");
    setTimeout(function () { d.ctl.removeAttribute("data-ts-drag"); }, 600);
    schedule();
  }, { capture: true, passive: true });

  // 拖动结束那一下会补发 click，别让按钮再跳一屏
  document.addEventListener("click", function (ev) {
    var ctl = ev.target.closest ? ev.target.closest(".tabbed-control") : null;
    if (ctl && ctl.hasAttribute("data-ts-drag")) {
      ev.preventDefault();
      ev.stopPropagation();
      ctl.removeAttribute("data-ts-drag");
    }
  }, true);

  // 点选标签后把它整块滚进视野（含 8px 边距），选中的 tab 不会是半截
  document.addEventListener("click", function (ev) {
    var lab = ev.target.closest ? ev.target.closest(".tabbed-labels > label") : null;
    if (!lab) return;
    setTimeout(function () {
      var labels = lab.parentNode;
      if (!labels) return;
      var lr = labels.getBoundingClientRect();
      var r = lab.getBoundingClientRect();
      if (r.left < lr.left + EDGE) labels.scrollLeft -= (lr.left + EDGE - r.left);
      else if (r.right > lr.right - EDGE) labels.scrollLeft += (r.right - (lr.right - EDGE));
      schedule();
    }, 0);
  }, true);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", schedule);
  }
  [120, 600, 1800].forEach(function (ms) { setTimeout(schedule, ms); });
})();
