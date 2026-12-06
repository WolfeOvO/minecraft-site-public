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
 * v4（2026-10-29，性能重写；v3 及以前在 5MB 大页上会卡住主线程）：
 *   - **读写分离**：v3 在同一个循环里「读 clientWidth/scrollWidth → 写 classList.add」，
 *     大版本页有 2400+ 个 tabbed-set，每次写都把布局失效、下一次读又强制重排，
 *     实测一次 refresh 要 ~0.9s 脚本 + 84 次重排。现在先只读量完所有行，再批量加类，
 *     最后统一补量一次，整轮只触发 1–2 次布局。
 *   - **toggle 只量被展开的那张卡**：以前任何一张卡展开都会全站 2400 个 set 重量一遍
 *     （展开一张卡要 3s）。现在 scope 到该 details 内部，卡外的行沿用上次结论。
 *   - **角标元素缓存**：paint 以前每帧对每个行做两次 `:scope >` 选择器查询；现在行建立时
 *     一并记住 next/prev，滚动时只重算「正在滚的那一行」。
 *   - 不再给四个定时器各跑一次全量 refresh，只在 DOMContentLoaded / load / fonts.ready
 *     各排一次（同一帧合并），另外补一次 1.2s 的兜底。
 */
(function () {
  if (window.__tabScrollInited4) return;
  window.__tabScrollInited4 = 1;

  var FLOW = "md-tabs--flow";
  var END = 2;     // 离最右 2px 内算「到头」
  var EDGE = 8;    // 标签滚进视野时留的边距

  var rows = [];              // 当前已量过且可见的行
  var rowOf = new WeakMap();  // labels → row，滚动时 O(1) 定位
  var rowSet = new WeakSet(); // 已在 rows 里的 set，避免重复

  function findChild(el, cls) {
    var kids = el.children;
    for (var i = 0; i < kids.length; i += 1) {
      if (kids[i].classList && kids[i].classList.contains(cls)) return kids[i];
    }
    return null;
  }

  function setHidden(el, hide) {
    if (el && el.hidden !== hide) el.hidden = hide;
  }

  // Fonts, source icons and Ore's reserved gutters can change the usable width
  // after initial hydration. Check this row's live boundary before hiding an arrow.
  function paintRow(r) {
    var x = r.labels.scrollLeft;
    var max = r.labels.scrollWidth - r.labels.clientWidth;
    r.max = max > END ? max : 0;
    var on = r.max > 0;
    setHidden(r.next, !(on && x < r.max - END));
    setHidden(r.prev, !(on && x > END));
  }

  function paint() {
    for (var i = 0; i < rows.length; i += 1) paintRow(rows[i]);
  }

  // 单次量测：只读，不写。返回 [{set, labels, over}]
  function measure(sets) {
    var recs = [];
    for (var i = 0; i < sets.length; i += 1) {
      var set = sets[i];
      var labels = findChild(set, "tabbed-labels");
      if (!labels) continue;
      // 隐藏面板（未激活的 tab / 收起的卡）clientWidth 为 0，直接跳过；
      // 展开/切换时会带着 scope 再来量一次。
      var cw = labels.clientWidth;
      if (!cw) continue;
      recs.push({ set: set, labels: labels, cw: cw, over: labels.scrollWidth - cw });
    }
    return recs;
  }

  function buildRows(recs) {
    var out = [];
    for (var i = 0; i < recs.length; i += 1) {
      var r = recs[i];
      // 不溢出的行也留一条记录：paint 时把 Material 可能打开的角标关掉。
      var row = {
        set: r.set,
        labels: r.labels,
        next: findChild(r.set, "tabbed-control--next"),
        prev: findChild(r.set, "tabbed-control--prev"),
        max: r.over > END ? r.over : 0      // 加过 md-tabs--flow 后补量的真实可滚动距离
      };
      out.push(row);
      rowOf.set(r.labels, row);
      rowSet.add(r.set);
    }
    return out;
  }

  // 全量/局部量测。scope 为 document 时重建 rows；为某个 details 时只替换该子树的行。
  function refresh(scope) {
    var full = !scope || scope === document;
    var sets = full
      ? document.querySelectorAll(".tabbed-set")
      : scope.querySelectorAll(".tabbed-set");
    var recs = measure(sets);

    // ---- 写阶段：批量加留白类（只写一次，之后统一补量）
    var added = 0;
    for (var i = 0; i < recs.length; i += 1) {
      if (recs[i].over > 1 && !recs[i].set.classList.contains(FLOW)) {
        recs[i].set.classList.add(FLOW);
        added += 1;
      }
    }
    if (added) {
      // 一次性让布局落地（读一行即可），再补量受影响的那些行
      for (var j = 0; j < recs.length; j += 1) {
        if (recs[j].set.classList.contains(FLOW)) {
          recs[j].over = recs[j].labels.scrollWidth - recs[j].labels.clientWidth;
        }
      }
    }

    if (full) {
      rows = buildRows(recs);
      rowOf = new WeakMap();
      rowSet = new WeakSet();
      for (var k = 0; k < rows.length; k += 1) {
        rowOf.set(rows[k].labels, rows[k]);
        rowSet.add(rows[k].set);
      }
    } else {
      // 丢掉 scope 内旧行，再补新行
      var inside = new Set();
      for (var m = 0; m < recs.length; m += 1) inside.add(recs[m].set);
      rows = rows.filter(function (r) { return !inside.has(r.set) && r.set.isConnected; });
      var fresh = buildRows(recs);
      for (var n = 0; n < fresh.length; n += 1) rows.push(fresh[n]);
    }
    paint();
  }

  var queued = null;   // null | document | element
  function schedule(scope) {
    if (queued === document) return;               // 已经排了全量，不用再排
    if (scope === document || !queued) queued = scope || document;
    requestAnimationFrame(function () {
      var s = queued;
      queued = null;
      refresh(s);
      // Material 的 scroll 处理器比我们晚注册，可能把 hidden 写回去；补一拍
      requestAnimationFrame(paint);
    });
  }

  var scrollRaf = false;
  var scrollRow = null;
  document.addEventListener("scroll", function (ev) {
    var t = ev.target;
    if (!t || !t.classList || !t.classList.contains("tabbed-labels")) return;
    scrollRow = rowOf.get(t) || null;
    if (scrollRaf || !scrollRow) return;
    scrollRaf = true;
    requestAnimationFrame(function () {
      scrollRaf = false;
      if (scrollRow) paintRow(scrollRow);
    });
  }, true);

  // 展开/收起一张卡：只量这张卡里的 tab 行（v3 是全站重量，5MB 页面上要 3s）
  document.addEventListener("toggle", function (ev) {
    var t = ev.target;
    if (t && t.tagName === "DETAILS" && t.open) schedule(t);
    else schedule(document);
  }, true);

  window.addEventListener("resize", function () { schedule(document); });

  // The native theme can write [hidden] after our scroll callback using an older
  // width snapshot. Reconcile only that changed control, without timers or a
  // whole-document remeasure. setHidden is idempotent, so our own writes settle.
  var controlObserver = new MutationObserver(function (records) {
    var changed = new Set();
    records.forEach(function (record) {
      var control = record.target;
      if (!control.classList.contains('tabbed-control')) return;
      var labels = findChild(control.parentElement, 'tabbed-labels');
      var row = labels && rowOf.get(labels);
      if (row) changed.add(row);
    });
    changed.forEach(paintRow);
  });
  function observeControls() {
    controlObserver.observe(document.body, { subtree: true, attributes: true, attributeFilter: ['hidden'] });
  }
  if (document.body) observeControls();
  else document.addEventListener('DOMContentLoaded', observeControls, { once: true });

  // 切 tab：新面板里的嵌套 tab 行第一次可见，需要补量（scope 到被点的 set）
  document.addEventListener("click", function (ev) {
    var lab = ev.target.closest ? ev.target.closest(".tabbed-labels > label") : null;
    if (!lab) return;
    var set = lab.parentNode && lab.parentNode.parentNode;
    requestAnimationFrame(function () {
      if (set && set.classList && set.classList.contains("tabbed-set")) refresh(set);
      else schedule(document);
    });
  }, true);

  // ---------------------------------------------------------------- 角标拖动
  // Material 把角标里的 <button> 当点击目标，手指按在上面横拖时手势被吞掉。
  // 这里自己接管：位移超过 6px 就按手指位移写 scrollLeft；否则留给按钮的 click。
  var drag = null;

  document.addEventListener("touchstart", function (ev) {
    if (ev.touches.length !== 1) return;
    var ctl = ev.target.closest ? ev.target.closest(".tabbed-control") : null;
    if (!ctl || !ctl.parentNode || !ctl.parentNode.classList) return;
    if (!ctl.parentNode.classList.contains("tabbed-set")) return;
    var labels = findChild(ctl.parentNode, "tabbed-labels");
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
    schedule(d.labels.parentNode || document);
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
      var row = rowOf.get(labels);
      if (row) paintRow(row);
    }, 0);
  }, true);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { schedule(document); });
  } else {
    schedule(document);
  }
  window.addEventListener("load", function () { schedule(document); });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { schedule(document); }).catch(function () {});
  }
  setTimeout(function () { if (!rows.length) schedule(document); }, 1200);
})();
