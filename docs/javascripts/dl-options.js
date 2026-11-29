/* 「下载选项」下拉：自己画的菜单，跟站点主题同一套配色。
 *
 * 用法一（推荐，服务端直接给结构）：
 *   <div class="dl-opts">
 *     <button type="button" class="dl-opts__btn">下载选项</button>
 *     <div class="dl-opts__menu"> … </div>
 *   </div>
 *
 * 下载目标、源站/镜像选项和计数身份由规范 JSON 在生成前声明。
 * 本脚本只绑定菜单交互，不从 href 派生或追加任何下载目标。
 * 下载量走同源 /api/github/assetcounts 读取 GitHub 官方统计。
 */
(function () {
  "use strict";
  if (window.__dlOptsInited) return;
  window.__dlOptsInited = 1;



  /** 复用站内已有的下载图标（Material SVG），拿不到才退回文字箭头。 */
  function iconNode(source) {
    var svg = source && source.querySelector("svg");
    if (svg) {
      var clone = svg.cloneNode(true);
      clone.setAttribute("aria-hidden", "true");
      clone.setAttribute("focusable", "false");
      clone.classList.add("dl-opts__ico");
      return clone;
    }
    var span = document.createElement("span");
    span.className = "dl-opts__ico";
    span.textContent = "⬇";
    return span;
  }

  function closeAll(except) {
    document.querySelectorAll(".dl-opts.is-open").forEach(function (box) {
      if (box === except) return;
      var menu = box.querySelector(".dl-opts__menu");
      if (menu && menu.matches(":popover-open")) menu.hidePopover();
      box.classList.remove("is-open");
      var b = box.querySelector(".dl-opts__btn");
      if (b) b.setAttribute("aria-expanded", "false");
      if (active && active.box === box) active = null;
    });
  }

  /** 菜单挂在表格/卡片的滚动容器里会被裁掉，统一改成 fixed 定位贴住按钮。
   *  上下都要能贴边：下面放不下时菜单紧贴按钮上沿，不留大段空白。 */
  function place(btn, menu) {
    if (!btn || !menu) return;
    var GAP = 6, EDGE = 8;
    var vw = document.documentElement.clientWidth;
    var vh = window.innerHeight || document.documentElement.clientHeight;
    var r = btn.getBoundingClientRect();

    menu.style.position = "fixed";
    menu.style.right = "auto";
    menu.style.maxHeight = "none";
    menu.style.overflowY = "visible";
    var w = Math.min(Math.max(r.width, 288), vw - EDGE * 2);
    menu.style.width = Math.round(w) + "px";
    menu.style.minWidth = "0";

    var h = menu.offsetHeight || 0;
    var below = vh - r.bottom - GAP - EDGE;
    var above = r.top - GAP - EDGE;
    var top;

    if (h <= below) {
      top = r.bottom + GAP;
    } else if (h <= above) {
      top = r.top - GAP - h;
    } else if (above > below) {
      var maxAbove = Math.max(40, above);
      menu.style.maxHeight = Math.round(maxAbove) + "px";
      menu.style.overflowY = "auto";
      top = r.top - GAP - Math.min(h, maxAbove);
    } else {
      var maxBelow = Math.max(40, below);
      menu.style.maxHeight = Math.round(maxBelow) + "px";
      menu.style.overflowY = "auto";
      top = r.bottom + GAP;
    }

    var left = Math.min(Math.max(EDGE, r.left), Math.max(EDGE, vw - w - EDGE));
    menu.style.left = Math.round(left) + "px";
    menu.style.top = Math.round(top) + "px";
    menu.style.setProperty("--dl-enter-y", top < r.top ? "6px" : "-6px");
    menu.style.transformOrigin = top < r.top ? "bottom left" : "top left";
  }

  /** fixed 菜单不会自己跟着页面走：滚动/转屏时按当前按钮位置重算，否则会飘在旧位置上。
   *  直接同步重算，不排 rAF：后台标签页/无帧环境下 rAF 可能永不回调，菜单就冻住了。 */
  var active = null;

  function follow() {
    if (!active) return;
    var r = active.btn.getBoundingClientRect();
    var vh = window.innerHeight || document.documentElement.clientHeight;
    if (!active.btn.isConnected || r.bottom < 0 || r.top > vh || r.right < 0 || r.left > innerWidth) { closeAll(null); return; }
    place(active.btn, active.menu);
  }

  var serial = 0;
  function wire(box) {
    if (box.__wired) return;
    box.__wired = 1;
    var btn = box.querySelector(".dl-opts__btn");
    var menu = box.querySelector(".dl-opts__menu");
    if (!btn || !menu) return;
    menu.id = menu.id || "game-dl-options-" + (++serial);
    menu.setAttribute("popover", "auto");
    menu.setAttribute("aria-label", "下载源");
    btn.setAttribute("aria-controls", menu.id);
    btn.setAttribute("aria-haspopup", "true");
    btn.setAttribute("aria-expanded", "false");
    // An auto-popover may light-dismiss on pointerup before click arrives.
    // Preserve the user's pointerdown intent rather than reopening it on click.
    var pointerWasOpen = null;
    btn.addEventListener("pointerdown", function (ev) {
      if (ev.button === 0) pointerWasOpen = menu.matches(":popover-open");
    });
    btn.addEventListener("pointercancel", function () { pointerWasOpen = null; });
    btn.addEventListener("click", function (ev) {
      ev.preventDefault();
      ev.stopPropagation();
      var wasOpen = ev.detail > 0 && pointerWasOpen !== null ? pointerWasOpen : menu.matches(":popover-open");
      pointerWasOpen = null;
      if (!wasOpen) {
        closeAll(box);
        menu.showPopover({source:btn}); box.classList.add("is-open");
        btn.setAttribute("aria-expanded", "true");
        active = { box: box, btn: btn, menu: menu };
        place(btn, menu);
      } else {
        if (menu.matches(":popover-open")) menu.hidePopover();
        box.classList.remove("is-open"); btn.setAttribute("aria-expanded", "false");
        if (active && active.box === box) active = null;
      }
    });
    menu.addEventListener("click", function (ev) { ev.stopPropagation(); });
    menu.addEventListener("toggle", function () {
      var open = menu.matches(":popover-open");
      box.classList.toggle("is-open", open); btn.setAttribute("aria-expanded", String(open));
      if (!open && active && active.box === box) active = null;
    });
    btn.addEventListener("keydown", function (ev) {
      if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp" && ev.key !== " ") return;
      ev.preventDefault();
      if (ev.key === " ") { btn.click(); return; }
      if (!menu.matches(":popover-open")) btn.click();
      var links = menu.querySelectorAll(".dl-opts__item");
      links[ev.key === "ArrowDown" ? 0 : links.length - 1].focus();
    });
    menu.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        ev.preventDefault(); ev.stopPropagation(); menu.hidePopover(); box.classList.remove("is-open"); btn.setAttribute("aria-expanded", "false"); btn.focus(); return;
      }
      if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
      ev.preventDefault();
      var links = [].slice.call(menu.querySelectorAll(".dl-opts__item"));
      var index = links.indexOf(document.activeElement);
      links[(index + (ev.key === "ArrowDown" ? 1 : links.length - 1) + links.length) % links.length].focus();
    });
  }

  /** 没现成图标时用 Material 的下载图形（与站内按钮同款，随 currentColor 变色）。 */
  function iconSvg() {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "dl-opts__ico");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    var path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("fill", "currentColor");
    path.setAttribute("d", "M5,20H19V18H5M19,9H15V3H9V9H5L12,16L19,9Z");
    svg.appendChild(path);
    return svg;
  }

  function item(label, href, iconSrc, extras) {
    var a = document.createElement("a");
    a.className = "dl-opts__item";
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener";
    a.appendChild(iconSrc ? iconNode(iconSrc) : iconSvg());
    var name = document.createElement("span");
    name.className = "dl-opts__label";
    name.textContent = label;
    a.appendChild(name);
    (extras || []).forEach(function (node) { if (node) a.appendChild(node); });
    return a;
  }



  /** 一次性问后端要 GitHub 官方下载量（按 repo+tag 缓存），回填到源站与镜像两项。 */
  function fillCounts(root) {
    var boxes = [].slice.call((root || document).querySelectorAll(".dl-opts[data-src]"));
    var urls = [];
    boxes.forEach(function (box) {
      if (box.dataset.counted) return;
      var u = box.dataset.src;
      if (u && urls.indexOf(u) < 0) urls.push(u);
    });
    if (!urls.length) return;
    boxes.forEach(function (box) { box.dataset.counted = "1"; });
    for (var i = 0; i < urls.length; i += 50) {
      (function (chunk) {
        fetch("/api/github/assetcounts?urls=" + encodeURIComponent(chunk.join(",")), { cache: "no-store" })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            var counts = (data && data.counts) || {};
            boxes.forEach(function (box) {
              var n = counts[box.dataset.src];
              if (typeof n !== "number") return;
              var official = "GitHub 官方统计：" + n.toLocaleString("zh-CN") + " 次下载";
              // 有站点计数（.dlc）时可见数字统一用本站计数，官方下载量只进 tooltip：
              // 同一个文件两项并排显示两个不同的「次数」会误导（2026-11-03）。
              var hasDlc = !!box.querySelector(".dlc");
              box.querySelectorAll(".dl-opts__meta").forEach(function (el) {
                if (hasDlc) return;
                el.textContent = n.toLocaleString("zh-CN") + " 次下载";
                el.title = "GitHub 官方统计的文件下载次数";
              });
              if (hasDlc) {
                box.querySelectorAll(".dl-opts__item").forEach(function (el) { el.title = official; });
              }
            });
          })
          .catch(function () { /* 静默：取不到就不显示 */ });
      })(urls.slice(i, i + 50));
    }
  }

  function scan(root) {
    // Targets and count identities are compiled in the sealed JSON snapshot.
    // Browser code enhances only interaction and never derives new URLs.
    (root || document).querySelectorAll(".dl-opts").forEach(wire);
    fillCounts(root);
  }

  window.DLOptions = { scan: scan, item: item, wire: wire, iconNode: iconNode, iconSvg: iconSvg };

  function start() {
    scan(document);
    document.addEventListener("click", function () { closeAll(null); });
    document.addEventListener("pointerdown", function (ev) {
      if (active && !active.btn.contains(ev.target) && !active.menu.contains(ev.target)) closeAll(null);
    }, true);
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") closeAll(null);
    });
    // 菜单是 fixed 的：滚动（含横向滚动容器，用捕获阶段）或转屏时贴着按钮重新定位，
    // 不能一滚就收起——用户会觉得「点了没反应」，收起反而看不出错位已经修好。
    document.addEventListener("scroll", follow, true);
    window.addEventListener("resize", follow);
    if (window.document$ && typeof window.document$.subscribe === "function") {
      window.document$.subscribe(function () { scan(document); });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
