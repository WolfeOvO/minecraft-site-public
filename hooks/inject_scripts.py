"""把自定义脚本塞进页面，绕开 Cloudflare Rocket Loader。

背景（2026-10-25 实测）：
  - 外链 <script src> 被 Rocket Loader 接管，即使带 data-cfasync="false"，
    仍然出现「资源 200、就是不执行」（0-16 页等 14 秒 __lcTriggers 还是 false）；
  - 但**动态插入**的脚本能正常执行；
  - HTML 属性里的内联处理器（onerror/onload）不是 script 标签，RL 不接管。

做法：塞一个 1px 图片，用它的 onerror/onload 内联处理器 append <script> 加载真正的
脚本；每个脚本顶部都有 window.xxx 幂等锁，重复执行也无害。

改脚本文件名时只要改下面的 SRC 常量（CF 对 .js 自己定 4 小时 TTL，必须换名）。
"""


TABSCROLL_SRC = "/javascripts/tabscroll.v3.js"
DLCOUNT_SRC = "/javascripts/dlcount.v1.js"


def _boot(src, flag):
    return (
        "(function(){if(window." + flag + ")return;window." + flag + "=1;"
        'var s=document.createElement(&quot;script&quot;);s.src=&quot;' + src + '&quot;;'
        "s.setAttribute(&quot;data-cfasync&quot;,&quot;false&quot;);document.body.appendChild(s);})()"
    )


def _img(src, flag):
    # data URL 在 Chrome 里可能触发 load 而不是 error，两个都绑，谁先到算谁
    boot = _boot(src, flag)
    return ('<img src="data:image/gif;base64,R0lGOD" alt="" width="1" height="1" '
            'style="position:absolute;left:-9999px" '
            'onerror="' + boot + '" onload="' + boot + '">')


def on_post_page(output: str, page, config) -> str:
    """按页面内容注入 tab 与下载计数脚本。"""
    head = ""

    if "tabbed-labels" in output and "__tsLoader" not in output:
        head += _img(TABSCROLL_SRC, "__tsLoader")
    if 'class="dlc"' in output and "__dlcLoader" not in output:
        head += _img(DLCOUNT_SRC, "__dlcLoader")
    if not head:
        return output
    return output.replace("</body>", head + "\n</body>")
