"""Accessible, local-only device facts for the game home pages."""
from html import escape

FIELDS = (
    ('viewport', '当前视口'), ('screen', '屏幕 / 像素密度'), ('touch', '触摸能力'),
    ('cores', '逻辑线程'), ('memory', '设备内存'), ('language', '语言'),
    ('wow64', 'Windows WOW64'),
)


def device_panel():
    fields = ''.join('<div class="ore-device-item"><dt>' + escape(label) + '</dt><dd data-device-field="' + key + '">未提供</dd></div>' for key, label in FIELDS)
    return '''<section class="ore-device-panel" data-device-panel aria-labelledby="device-info">
<style>
.ore-device-panel{min-width:0;margin:18px 0;border:1px solid #1e1e1f;background:#313233;color:#fff;padding:14px}
.ore-device-panel>h2{margin:0 0 10px!important;padding:0!important;border:0!important;text-align:left!important;font-size:19px!important;color:inherit!important}
.ore-device-panel [hidden]{display:none!important}
.ore-device-panel p{margin:8px 0;font-size:13px;line-height:1.6}
.ore-device-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 16px;margin:0}
.ore-device-item{min-width:0;padding:8px 0;border-top:1px solid #ffffff22}.ore-device-item dt{font-size:12px;color:#b1b2b5}.ore-device-item dd{margin:3px 0 0;font-size:14px;overflow-wrap:anywhere}
.ore-device-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:10px}.ore-device-actions label{display:flex;align-items:center;gap:8px;min-width:0;font-size:14px}.ore-device-actions select{min-width:0;max-width:100%;height:42px;border:2px solid #1e1e1f;background:#242425;color:#fff;padding:6px;font-size:14px}.ore-device-actions button{margin:0}
.ore-device-panel details{font-size:13px!important}.ore-device-panel pre{white-space:pre-wrap;overflow-wrap:anywhere}
body[data-game="stardew"] .ore-device-panel{border-color:#5c2c16;background:#fff2cc;color:#4a2306}body[data-game="stardew"] .ore-device-item{border-color:#b6753f55}body[data-game="stardew"] .ore-device-item dt{color:#6b3b17}body[data-game="stardew"] .ore-device-actions select{border-color:#5c2c16;background:#f7df9c;color:#4a2306}
@media(max-width:1000px){.ore-device-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:520px){.ore-device-grid{grid-template-columns:minmax(0,1fr)}.ore-device-actions{align-items:stretch;flex-direction:column}.ore-device-actions label{display:block}.ore-device-actions select{display:block;width:100%;margin-top:6px}}
</style>
<h2 id="device-info">设备检测 · <span data-device-field="platform">当前设备</span></h2>
<p data-device-field="status" role="status">启用 JavaScript 后显示与当前系统相关的信息；仅本机读取，不上传。</p>
<dl class="ore-device-grid" data-device-primary></dl>
<div class="ore-device-actions"><label data-device-target-control>指定目标架构 <select data-device-arch aria-label="指定目标架构"><option value="">自动 / 未指定</option></select></label><button type="button" class="md-button ore-button" data-device-refresh>重新检测</button></div>
<p data-device-field="target">未指定；不会据此屏蔽下载</p>
<details class="ore-device-details"><summary>浏览器信息与检测说明</summary><dl class="ore-device-grid">''' + fields + '''</dl><p data-device-field="note"></p><p>手动指定只表示下载目标，不更改检测结果；浏览器报告不等于已核验的硬件或全部兼容架构。</p><p>原始浏览器标识</p><pre data-device-field="ua">未提供</pre></details>
</section>'''
