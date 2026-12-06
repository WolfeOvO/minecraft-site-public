/* 修正 Material tab 行的横向滚动角标显隐。
 *
 * 背景（2026-10-27 用户实测）：iOS 1.1.7 那行「OneDrive / 百度 / 夸克 / 123云盘」
 * 刚好铺满（scrollWidth == clientWidth），右侧却一直挂着一个 opacity:1 的角标，
 * 压住最后一个标签；手指也划不动（可滚动距离 0/几像素，比 Chrome 的触摸阈值还小）。
 * Material 只在个别事件上重算这个状态，details 展开、切 tab、字体回流之后经常留残影。
 *
 * 这里按真实 scrollWidth/clientWidth 重新决定每个角的显隐：
 * 能滚才显示，滚到头就隐藏。用 rAF 延后执行，保证排在 Material 自己的处理器之后。
 */
(function () {
  if (window.__tabScrollInited) return;
  window.__tabScrollInited = 1;

  function fixSet(set) {
    var labels = set.querySelector(":scope > .tabbed-labels");
    if (!labels) return;
    var prev = set.querySelector(":scope > .tabbed-control--prev");
    var next = set.querySelector(":scope > .tabbed-control--next");
    var max = labels.scrollWidth - labels.clientWidth;
    var x = labels.scrollLeft;
    var scrollable = max > 1;
    if (next) next.hidden = !(scrollable && x < max - 1);
    if (prev) prev.hidden = !(scrollable && x > 1);
  }

  function runAll() {
    var sets = document.querySelectorAll(".tabbed-set");
    for (var i = 0; i < sets.length; i += 1) fixSet(sets[i]);
  }

  var queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () {
      queued = false;
      runAll();
    });
  }

  document.addEventListener("scroll", schedule, true);
  document.addEventListener("toggle", schedule, true);      // details 展开/收起
  document.addEventListener("click", schedule, true);       // 切 tab
  window.addEventListener("resize", schedule);
  window.addEventListener("load", schedule);
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(schedule).catch(function () {});
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", schedule);
  }
  [80, 400, 1200, 2500].forEach(function (ms) { setTimeout(schedule, ms); });
})();
