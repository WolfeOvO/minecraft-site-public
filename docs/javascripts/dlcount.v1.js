/* 下载计数：按钮最右侧的「下载图标 + 次数」。
 *
 * 数据流：
 *   - 数字由构建期从 counts.db 读好烧进 HTML（data-n），首屏不请求接口、不闪 0；
 *   - 页面加载后向 /api/dl/counts 批量取一次真实值（HTML 可能被缓存成旧快照）；
 *   - 点击按钮时本地先 +1（立刻有反馈），再 POST /api/dl/hit，回填服务端权威值。
 *
 * 计数口径：一次点击 +1，不去重；comma 分隔、不缩略（用户要求）。
 */
(function () {
  "use strict";
  if (window.__dlcInited) return;      // Rocket Loader / document$ 可能各跑一次
  window.__dlcInited = 1;

  try {
    // 不再限定 .mc-button：下载选项菜单里两项都是普通 <a>（.dl-opts__item），
    // 但同样挂着 .dlc（同一个 key），也要一起刷新与 +1。
    var SEL = ".dlc[data-k]";
    var CHUNK = 800;

    function fmt(n) {
      n = Math.max(0, Math.round(Number(n) || 0));
      return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");   // 每 3 位半角逗号
    }

    function read(el) {
      var n = parseInt(el.dataset.n || "0", 10);
      return isNaN(n) ? 0 : n;
    }

    function paint(el, n) {
      el.dataset.n = String(n);
      var label = el.querySelector(".dlc-n");
      if (label) label.textContent = fmt(n);
      el.setAttribute("title", "本站统计的下载次数：" + fmt(n) + " 次");
    }

    function post(url, payload, done) {
      var body = JSON.stringify(payload);
      try {
        fetch(url, {
          method: "POST",
          credentials: "same-origin",
          keepalive: true,                  // 点击后立刻跳走也能发出去
          headers: { "content-type": "application/json" },
          body: body
        }).then(function (r) {
          return r.ok ? r.json() : null;
        }).then(function (data) {
          if (data && done) done(data);
        }).catch(function () { /* 静默：计数失败不影响下载 */ });
      } catch (e) {
        try {
          if (navigator.sendBeacon) {
            navigator.sendBeacon(url, new Blob([body], { type: "application/json" }));
          }
        } catch (e2) { /* 忽略 */ }
      }
    }

    function paintKey(key, n) {
      // 同一文件可能在本页出现多次（同 URL 不同来源位置），一起更新
      var nodes = document.querySelectorAll(SEL);
      for (var i = 0; i < nodes.length; i++) {
        if (nodes[i].dataset.k === key) paint(nodes[i], n);
      }
    }

    function hit(el) {
      var key = el.dataset.k;
      if (!key) return;
      var next = read(el) + 1;
      paintKey(key, next);                  // 乐观 +1
      var anchor = el.closest ? el.closest("a") : null;
      post("/api/dl/hit",
        { k: key, u: (anchor && anchor.href) || "", p: location.pathname },
        function (data) {
          if (data && typeof data.n === "number") paintKey(key, data.n);
        });
    }

    function refresh() {
      var nodes = Array.prototype.slice.call(document.querySelectorAll(SEL));
      if (!nodes.length) return;
      var byKey = {};
      nodes.forEach(function (el) {
        var k = el.dataset.k;
        (byKey[k] = byKey[k] || []).push(el);
      });
      var keys = Object.keys(byKey);
      for (var i = 0; i < keys.length; i += CHUNK) {
        (function (chunk) {
          post("/api/dl/counts", { keys: chunk }, function (data) {
            if (!data || !data.counts) return;
            chunk.forEach(function (k) {
              var n = data.counts[k];
              if (typeof n !== "number") return;
              byKey[k].forEach(function (el) { paint(el, n); });
            });
          });
        })(keys.slice(i, i + CHUNK));
      }
    }

    function bind() {
      if (window.__dlcBound) return;
      window.__dlcBound = 1;
      document.addEventListener("click", function (ev) {
        var t = ev.target;
        if (!t || !t.closest) return;
        var a = t.closest("a");
        if (!a) return;
        var el = a.querySelector(".dlc[data-k]");
        if (el) hit(el);
      }, true);
      // 中键/⌘ 点击不触发 click，单独算一次
      document.addEventListener("auxclick", function (ev) {
        if (ev.button !== 1) return;
        var t = ev.target;
        if (!t || !t.closest) return;
        var a = t.closest("a");
        if (!a) return;
        var el = a.querySelector(".dlc[data-k]");
        if (el) hit(el);
      }, true);
    }

    var started = false;
    function once() {
      if (started) return;
      started = true;
      bind();
      refresh();
    }

    if (window.document$ && typeof window.document$.subscribe === "function") {
      window.document$.subscribe(function () { setTimeout(once, 80); });
    }
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", function () { setTimeout(once, 150); }, { once: true });
    } else {
      setTimeout(once, 150);
    }
  } catch (e) {
    if (window.console) console.error("[dlcount]", e);
  }
})();
