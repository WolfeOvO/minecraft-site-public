"""Page-at-a-time emission from exact v2 route owners.

The emitter retains a current release detail and current page only. File writes
are atomic; yielded values are receipts, never page bodies or platform arrays.
"""
from pathlib import Path
import hashlib
import json
import os
import re

from .views import CompiledReleaseView
from .snapshot_io import safe_relative
from ..model import major_for


def detail(store, platform, original):
    members = (original.get('catalog_view') or {}).get('member_ids') or []
    if not members:
        return original
    rows = []
    size = 0
    for ident in members:
        row = original if ident == original['version_id'] else store.version(platform, ident)
        size += len(json.dumps(row, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        if size > 32*1024**2:
            raise ValueError('Release detail working-set byte budget exceeded')
        rows.append(row)
    return CompiledReleaseView(platform, rows, detached=False).detail(original)


def write_page(docs, route, text, *, max_bytes=32*1024**2):
    safe_relative(route)
    root = Path(docs)
    path = root/route
    if any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError('Page output must not contain symlinks')
    body = text.encode('utf-8')
    if len(body) > max_bytes:
        raise ValueError('Page output exceeds byte budget')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.'+path.name+'.next')
    with temporary.open('xb') as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    return {'route': route, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest()}


def emit_leaves(platform, store, *, docs):
    from ..pages import version_page
    names = store.small_payload('update_names.json')
    from ..config import BEDROCK_DEVICES, EDU_DEVICES
    names = (names.get('bedrock' if platform in BEDROCK_DEVICES else 'java') or {}) if platform not in EDU_DEVICES and platform != 'stardew' else {}
    for route, owner in store.iter_payload('routes.'+platform+'.json'):
        original = store.version(platform, owner['version_id'])
        current = detail(store, platform, original)
        major = major_for(platform, original['v'])
        title = str(major).removesuffix('.x')+'.X' if str(major).endswith('.x') else str(major)
        if names.get(major):
            title += ' · '+names[major]
        relative = route.removesuffix('/index.html')+'.md'
        text = version_page(platform, major, title, current, [])
        yield write_page(docs, relative, text)


def write_chunks(docs,route,chunks,*,max_bytes=32*1024**2):
    safe_relative(route)
    path=Path(docs)/route
    if any(parent.is_symlink() for parent in (path,*path.parents)):
        raise ValueError('Page output must not contain symlinks')
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.'+path.name+'.next')
    size=0;sha=hashlib.sha256()
    try:
        with temporary.open('xb') as stream:
            for chunk in chunks:
                body=chunk.encode('utf-8');size+=len(body)
                if size>max_bytes:raise ValueError('Page output exceeds byte budget')
                sha.update(body);stream.write(body)
            stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)
    return {'route':route,'bytes':size,'sha256':sha.hexdigest()}


def listing_rows(store,platform,major,count):
    for number in range((count+127)//128):
        key=json.dumps([major,number],ensure_ascii=False,separators=(',',':'))
        yield from store.payload_item('listings.'+platform+'.json',key)


def emit_majors(platform,store,*,docs):
    from .. import pages
    from ..model import grouped_majors,major_slug,major_group,group_slug
    from ..config import DEVICES,PLATFORM_PATH,BEDROCK_DEVICES,EDU_DEVICES,CHANNEL_LABEL
    summary=store.payload_metadata('listings.'+platform+'.json')
    groups=grouped_majors(platform,[m['id'] for m in summary['majors']])
    all_names=store.small_payload('update_names.json')
    names=all_names.get('bedrock' if platform in BEDROCK_DEVICES else 'java') or {}
    if platform in EDU_DEVICES or platform=='stardew':names={}
    artwork=store.small_payload('wiki_artwork.json')
    wiki=((store.small_payload('wiki_update_links.json').get('devices') or {}).get(platform) or {})
    for major_info in summary['majors']:
        major,count=major_info['id'],major_info['count']
        def references():return listing_rows(store,platform,major,count)
        sections={'confirmed':0,'pending':0,'empty':0}
        for row in references():sections[row['section']]+=1
        label=str(major).removesuffix('.x')+'.X' if str(major).endswith('.x') else str(major)
        if names.get(major):label+=' · '+names[major]
        group=major_group(major)
        if len(groups.get(group) or [major])>1:
            up=f'../groups/{group_slug(group)}/index.md';up_label=group
        else:
            up=os.path.relpath(PLATFORM_PATH[platform],f'download/{platform}/{major_slug(major)}')
            up_label=f'{DEVICES[platform]} 版本库'
        order=('按发布顺序（新 → 旧）' if platform=='stardew' else '按版本号倒序'
               if platform in BEDROCK_DEVICES or platform in EDU_DEVICES else '按发布时间倒序')
        top=[f'# {DEVICES[platform]} · {label}',f'[← {up_label}]({up})',
             f'共 **{count}** 个版本，{order}。每个版本的文件信息在本页，下载 tab 在各自的「下载页」里。']
        if sections['empty']:
            top.append(f"其中 **{sections['empty']}** 个暂无安装包（上游已丢失 / 待证实），列在页尾小节里。")
        art=pages.render_artwork(platform,major,artwork)
        if art:top.append(art)
        # The Wiki helper only uses raw version strings for its numeric span.
        items=({'v':store.version(platform,r['version_id'])['v']} for r in references())
        block=pages.wiki_update_block(wiki.get(str(major)),items,major)
        if block:top.append(block)
        def chunks():
            yield '\n\n'.join(top)+'\n\n'
            for section in ('confirmed','empty','pending'):
                if section=='empty' and sections[section]:
                    yield (f"\n\n### 暂无安装包 · 上游已丢失 / 待证实（{sections[section]} 个）\n\n"
                           '这些版本上游标注为「已丢失」或「未发布待证实」，本站没有任何安装包，仅保留条目备查；可下载的正常版本见上方。\n\n')
                if section=='pending' and sections[section]:
                    yield (f"\n\n## 渠道待核 · {sections[section]}个版本\n\n"
                           '!!! warning "渠道说明"\n\n'
                           '    以下版本的发行渠道（正式版、测试版或预览版）暂未核实，单独列在此处；文件详情和下载入口照常保留。\n\n')
                first=True
                for reference in references():
                    if reference['section']!=section:continue
                    row=detail(store,platform,store.version(platform,reference['version_id']))
                    if not first:yield '\n' if section=='empty' else '\n\n'
                    first=False
                    if section=='empty':
                        meta=row.get('meta') or {};url=str(meta.get('wiki_page') or '');name=row['v']
                        name=f'[{name}]({url})' if url.startswith('http') else f'[{name}](https://zh.minecraft.wiki/w/{url})' if url else name
                        reason=('上游标注「已丢失」' if meta.get('mcappx_lost') else '上游标注「未发布 / 待证实」'
                                if meta.get('mcappx_unconfirmed') else '公开渠道暂无安装包')
                        from ..cards import _catalog_filter_attributes
                        marker=('<span class="ore-filter-placeholder" '+_catalog_filter_attributes(row)+'></span> ' if platform!='stardew' else '')
                        yield f"- {marker}{name} · {CHANNEL_LABEL.get(row.get('channel') or '', '版本')} —— {reason}"
                    else:
                        leaf=reference['route'].removesuffix('/index.html')+'.md'
                        href=os.path.relpath(leaf,f'download/{platform}/{major_slug(major)}')
                        text=pages.version_summary(row,href=href,siblings=[],filterable=platform!='stardew')
                        yield re.sub(r'\A## (.+)',r'### \1',text,count=1) if section=='pending' else text
            yield '\n'
        yield write_chunks(docs,f'download/{platform}/{major_slug(major)}/index.md',chunks())


def emit_indexes(platform,store,*,docs):
    from .. import pages
    from ..config import DEVICES,PLATFORM_PATH,GAMES,ARCH_NOTE,EDU_DEVICES,CHANNEL_LABEL,game_of,BEDROCK_DEVICES
    from ..model import grouped_majors,major_slug,group_slug
    from ..md import table,tabs
    summary=store.payload_metadata('listings.'+platform+'.json')
    majors={row['id']:row['count'] for row in summary['majors']}
    names=store.small_payload('update_names.json')
    names=(names.get('bedrock' if platform in BEDROCK_DEVICES else 'java') or {}) if platform not in EDU_DEVICES and platform!='stardew' else {}
    def label(major):
        value=str(major).removesuffix('.x')+'.X' if str(major).endswith('.x') else str(major)
        return value+' · '+names[major] if names.get(major) else value
    groups=grouped_majors(platform,list(majors))
    platform_rel=PLATFORM_PATH[platform];directory=os.path.dirname(platform_rel)
    to_download=os.path.relpath('download/'+platform,directory)
    links=[]
    for group,items in groups.items():
        count=sum(majors[m] for m in items)
        if len(items)==1:
            only=items[0]
            links.append(f'### {group}\n\n[{label(only)}]({to_download}/{major_slug(only)}/index.md)'
                +(f'{{ .md-button .button-all data-major-count="1" data-version-count="{count}" }}'
                  if platform!='stardew' else '{ .md-button .button-all }'))
            continue
        relative=f'download/{platform}/groups/{group_slug(group)}/index.md'
        back=os.path.relpath(platform_rel,os.path.dirname(relative))
        chips='\n'.join(f'[{label(m)}]({os.path.relpath(f"download/{platform}/{major_slug(m)}/index.md",os.path.dirname(relative))})'
            +(f'{{ .md-button .button-all data-version-count="{majors[m]}" }}' if platform!='stardew' else '{ .md-button .button-all }') for m in items)
        note='按年份倒序' if group=='快照' else '按版本号倒序'
        text=f'# {DEVICES[platform]} · {group}\n\n[← {DEVICES[platform]} 版本库]({back})\n\n共 **{len(items)}** 个大版本、{count} 个版本，{note}。\n\n{chips}\n'
        yield write_page(docs,relative,text)
        links.append(f'### {group}\n\n[{group} · {len(items)} 个大版本 · {count} 个版本]'
                     f'({os.path.relpath(relative,directory)}){{ .md-button .button-group }}')
    latest=store.payload_item('latest-projections.json',platform)
    release=latest['release'];development=latest['development']
    release_label='本站最近收录 · 正式版' if platform in EDU_DEVICES else '最新正式版'
    channel=development.get('channel') if development else ''
    test_label='最新快照' if channel=='snapshot' else '最新预览版' if channel=='preview' else '最新测试版'
    if platform in EDU_DEVICES:test_label='本站最近收录 · '+CHANNEL_LABEL.get(channel,'测试版')
    def block(row):return pages.version_card(row,siblings=[]) if row else '_暂无数据_'
    game=game_of(platform);h1=f"{GAMES[game]['title']} {DEVICES[platform]}" if platform!='stardew' else '星露谷物语 · Android'
    text=(f'# {h1} 版本库\n\n[← {GAMES[game]["title"]} 专题]({os.path.relpath(f"{game}/index.md",directory)})\n\n'
          f'{pages.platform_intro(platform)}{pages.help_hint(platform)}\n\n'
          f'{pages.install_notice(platform,directory)}\n\n???+ warning "注意"\n\n'
          f'{pages.platform_notice(platform)}\n\n{pages.launcher_section(platform)}\n## 最新版本\n\n'
          +tabs([(release_label,block(release)),(test_label,block(development)+pages.test_tab_note(platform))])
          +f'\n\n## 全部大版本\n\n按版本号年代分组，共 **{len(majors)}** 个大版本、{summary["display_count"]} 个版本。\n\n'
          +'\n\n'.join(links)+'\n\n## 架构说明\n\n'
          +table(['架构','适用情况'],[[f'`{arch}`',note] for arch,note in ARCH_NOTE[platform]])+'\n')
    yield write_page(docs,platform_rel,text)
