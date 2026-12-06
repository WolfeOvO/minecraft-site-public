/* 极早期性能补丁：把 `document.querySelector('label[for="id"]')` 变成 O(1) 查询。
 *
 * 为什么需要（2026-10-29 实测，/download/android/1-21/，111,220 个 DOM 节点）：
 *   Material for MkDocs 的 tabs 组件在初始化时为**每个 tab 输入**做一次
 *   `document.querySelector('label[for="__tabbed_N_M"]')`（bundle 里的 j() 就是
 *   document.querySelector），再把它包成 <a>。本页 2,422 个 tabbed-set / 6,917 个
 *   input，实测调用 9,298 次、累计 **92.9 秒**（单次约 10ms，属性选择器要在
 *   整棵 11 万节点的树上匹配），其余选择器加起来不到 1 秒 —— 这就是「多内容的
 *   大版本页打开卡死、点一下要好几秒」的根因。
 *
 * 做法：只拦「label[for=…]」这一种形状，用 `document.getElementById(id).labels[0]`
 * 取同一个元素。查不到 / 该元素没有 labels 时**原样退回原生实现**，所以语义不变
 * （label[for] 关联的就是这个 input 的 labels 列表）。其它选择器一律不碰。
 *
 * 注入方式见 scripts/postbuild.py：head 里一个极小 bootstrap + 每页一次同文件加载，
 * 两条路都幂等（window.__qsFast），确保早于 Material 的 DOMContentLoaded 初始化。
 */
(function () {
  if (window.__qsFast) return;
  window.__qsFast = 1;

  var proto = Document.prototype;
  var orig = proto.querySelector;
  if (typeof orig !== "function") return;

  var RE = /^label\[for=(?:"([^"]+)"|'([^']+)'|([^\]\s]+))\]$/;

  proto.querySelector = function (sel) {
    if (typeof sel === "string" && sel.length > 11 && sel.indexOf("label[for=") === 0) {
      var m = RE.exec(sel);
      if (m) {
        var id = m[1] || m[2] || m[3];
        var el = this.getElementById ? this.getElementById(id) : null;
        var labs = el && el.labels;
        if (labs && labs.length) return labs[0];      // 与原生结果同一个元素
        return orig.call(this, sel);                 // 关联异常时退回原生，语义保险
      }
    }
    return orig.call(this, sel);
  };
})();
