"""MC repository home and one canonical section/navigation definition."""
import re
from urllib.parse import urljoin

SECTION_ENTRIES=(
 ('MC 版本库',(('版本库总览','minecraft/versions/'),('Java 版','minecraft/java/'),('基岩版 · Android','minecraft/android/'),('基岩版 · iOS','minecraft/ios/'),('基岩版 · Windows','minecraft/windows/'),('教育版 · UWP','minecraft/edu-uwp/'),('教育版 · Win32','minecraft/edu-win32/'),('下载与启动器大全','minecraft/launchers/'),('zihao_il 版本库 · 自部署','minecraft/bbk/'),('星月 Minecraft 版本库 · 自部署','minecraft/spectrollay/'))),
 ('运行环境与工具下载',(('Java 运行库下载','runtime/java/'),('FCL 历史版本下载','minecraft/launchers/fcl/'))),
 ('模组与资源',(('模组加载器','resources/'),('模组与资源导航','minecraft/guide/mods/'))),
 ('开服与联机',(('服务端核心','server/'),('BDS · 基岩版官方服务端','server/bds/'),('服务端与开服资料','minecraft/guide/server/'),('服务器与找服','minecraft/guide/find/'))),
 ('资料与创作',tuple((title,'minecraft/guide/'+slug+'/') for title,slug in [('官方与购买','official'),('百科与资料','wiki'),('工具箱','tools'),('客户端与 PVP','clients'),('开发与文档','dev'),('社区与论坛','community'),('视频与教程','videos')])),
 ('用前必读与帮助',(('用前必读','preread/'),('使用帮助','minecraft/help/'))),
)


def repository_home(catalog: dict) -> str:
    lines=['# MC 仓库 {#minecraft}','','Minecraft 版本下载、运行环境、模组资源、开服工具、百科资料与社区入口。','','## 按主题浏览 {#mc-sections}','','<div class="mc-entry-grid" markdown="1">','']
    sections=[('MC 版本库',(('进入 MC 版本库','minecraft/versions/'),))]+list(SECTION_ENTRIES[1:])
    for i,(section,entries) in enumerate(sections):
        lines += [f'<section class="mc-entry-group" aria-labelledby="mc-section-{i}" markdown="1">','',f'### {section} {{#mc-section-{i}}}','']
        for label,path in entries:
            lines.append(f'[{label}](/gamelib/{path}){{ .md-button .entry-btn }}')
        lines+=['','</section>','']
    lines+=['</div>','']
    return '\n'.join(lines)


def versions_home(catalog: dict) -> str:
    from .pages import _legacy_game_page
    text=_legacy_game_page('minecraft',catalog)
    text=text.replace('# Minecraft\n','# MC 版本库\n',1)
    # The old topic generator resolves relative links at minecraft/, while this
    # index is one level deeper. Use canonical internal routes before projection.
    def link(m):
        value=m[1]
        if value.startswith(('http:','https:','/','#','mailto:')):return m[0]
        path=urljoin('/gamelib/minecraft/',value)
        if path.endswith('/index.md'):path=path[:-8]
        elif path.endswith('.md'):path=path[:-3]+'/'
        return ']('+path+')'
    return re.sub(r'\]\(([^)]+)\)',link,text)
