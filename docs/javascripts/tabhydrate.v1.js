/* 延迟水合的 tab 增强（配合 postbuild 的 data-tabs-lazy）。
 *
 * 背景：Material 的 tab 组件（bundle 里的 ri()）对页面上每个 [data-tabs] 都挂
 * ResizeObserver/MutationObserver 并强制布局，1-21 这种页面有 2500+ 个嵌套 tab 组、
 * 18 万节点，实测主线程会一直 100% 占满、load 事件永不触发（浏览器标签一直转圈）。
 *
 * 做法：构建后把「收起的卡片」里的 data-tabs 改成 data-tabs-lazy，Material 不再初始化
 * 这些组；卡片第一次展开时由本脚本补上 Material 那套增强：
 *   - 左右滚动角标（markup 与 Material 的 no() 完全一致，tabscroll.v4 会接管显隐）
 *   - 选中指示条的 --md-indicator-x / --md-indicator-width（CSS 自带 225ms 过渡，动效一致）
 *   - 角标点击滚动一屏、切 tab 时把选中标签滚进视野、字体/resize 后重量
 * 视觉与交互与 Material 原生增强一致；只是延后到展开那一刻。
 */
(function () {
  if (window.__tabHydrate) return;
  window.__tabHydrate = 1;

  var LAZY = "data-tabs-lazy";

  function findChild(el, cls) {
    var kids = el.children;
    for (var i = 0; i < kids.length; i += 1) {
      if (kids[i].classList && kids[i].classList.contains(cls)) return kids[i];
    }
    return null;
  }

  function makeControl(dir) {
    var wrap = document.createElement("div");
    wrap.className = "tabbed-control tabbed-control--" + dir;
    wrap.hidden = true;
    var btn = document.createElement("button");
    btn.className = "tabbed-button";
    btn.tabIndex = -1;
    btn.setAttribute("aria-hidden", "true");
    wrap.appendChild(btn);
    return wrap;
  }

  function activeInput(set) {
    var inputs = set.querySelectorAll(":scope > input");
    for (var i = 0; i < inputs.length; i += 1) if (inputs[i].checked) return inputs[i];
    return inputs[0] || null;
  }

  // 只读 → 写：一次取完选中标签的位置，再写两个自定义属性（transform/width 有 CSS 过渡）
  function paintIndicator(set) {
    var labels = findChild(set, "tabbed-labels");
    if (!labels || !labels.clientWidth) return;
    var input = activeInput(set);
    if (!input) return;
    var label = null;
    for (var i = 0; i < labels.children.length; i += 1) {
      if (labels.children[i].htmlFor === input.id) { label = labels.children[i]; break; }
    }
    if (!label) return;
    var x = label.offsetLeft;
    var w = label.offsetWidth;
    labels.style.setProperty("--md-indicator-x", x + "px");
    labels.style.setProperty("--md-indicator-width", w + "px");
    // Material 的原生行为：选中标签滚出可视区时把整块滚进来（留 16px）
    if (x < labels.scrollLeft || x + w > labels.scrollLeft + labels.clientWidth) {
      labels.scrollTo({ left: Math.max(0, x - 16), behavior: "smooth" });
    }
  }

  function hydrate(set) {
    if (!set.hasAttribute(LAZY)) return false;
    set.removeAttribute(LAZY);
    if (!findChild(set, "tabbed-control--next")) {
      set.appendChild(makeControl("prev"));
      set.appendChild(makeControl("next"));
    }
    if (!set.__thPaint) {
      set.__thPaint = 1;
      var labels = findChild(set, "tabbed-labels");
      if (labels) {
        var next = findChild(set, "tabbed-control--next");
        var prev = findChild(set, "tabbed-control--prev");
        labels.addEventListener("scroll", function () {
          // 角标显隐由 tabscroll.v4 负责；这里只保证「拖到头」时不残留
          if (next && labels.scrollLeft < 2) next.hidden = false;
          if (prev && labels.scrollLeft > 2) prev.hidden = false;
        }, { passive: true });
        if (prev) prev.addEventListener("click", function () {
          labels.scrollBy({ left: -labels.clientWidth, behavior: "smooth" });
        });
        if (next) next.addEventListener("click", function () {
          labels.scrollBy({ left: labels.clientWidth, behavior: "smooth" });
        });
      }
    }
    return true;
  }

  function hydrateTree(root) {
    var sets = root.querySelectorAll ? root.querySelectorAll("[" + LAZY + "]") : [];
    var n = 0;
    for (var i = 0; i < sets.length; i += 1) if (hydrate(sets[i])) n += 1;
    return n;
  }

  // 展开时同步水合（tabscroll 的 toggle 处理器把量测排在 rAF，晚于这里）
  document.addEventListener("toggle", function (ev) {
    var t = ev.target;
    if (t && t.tagName === "DETAILS" && t.open) hydrateTree(t);
  }, true);

  // 切换 tab / resize / 字体就绪后重量当前可见的指示条（隐藏面板 clientWidth=0 会跳过）
  function repaint(scope) {
    if (!scope || !scope.querySelectorAll) return;
    var sets = scope.querySelectorAll(".tabbed-set");
    for (var i = 0; i < sets.length; i += 1) {
      if (!sets[i].hasAttribute(LAZY)) paintIndicator(sets[i]);
    }
  }

  function scheduleRepaint(scope) {
    requestAnimationFrame(function () {
      requestAnimationFrame(function () { repaint(scope); });
    });
  }

  document.addEventListener("change", function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var set = t.closest(".tabbed-set");
    if (!set) return;
    paintIndicator(set);
    var card = t.closest("details");
    if (card) scheduleRepaint(card);   // 新露出来的嵌套组也要补
  }, true);

  window.addEventListener("resize", function () {
    var open = document.querySelectorAll("details[open]");
    for (var i = 0; i < open.length; i += 1) scheduleRepaint(open[i]);
  });

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () {
      var open = document.querySelectorAll("details[open]");
      for (var i = 0; i < open.length; i += 1) scheduleRepaint(open[i]);
    }).catch(function () {});
  }

  // 浅色/深色切换不影响几何，但主题切换会改字体度量，兜底一次
  window.addEventListener("load", function () {
    var open = document.querySelectorAll("details[open]");
    for (var i = 0; i < open.length; i += 1) scheduleRepaint(open[i]);
  });

  // 本脚本靠 1px 图片的 load 事件动态注入（绕 Rocket Loader），可能晚于用户展开第一张卡。
  // 补一次「已经展开的卡片」，再排一次兜底：这样先点开、后到的脚本也能把 tab 补全。
  function initOpen() {
    var sets = document.querySelectorAll("details[open] [" + LAZY + "]");
    for (var i = 0; i < sets.length; i += 1) hydrate(sets[i]);
    var open = document.querySelectorAll("details[open]");
    for (var j = 0; j < open.length; j += 1) scheduleRepaint(open[j]);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initOpen);
  } else {
    initOpen();
  }
  setTimeout(initOpen, 1500);
})();
