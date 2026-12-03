"""Pure download presentation: consume JSON controls, never inspect source caches."""
from collections import OrderedDict
from functools import lru_cache
from html import escape
import json
from pathlib import Path
import re

from ..md import tabs,DLC_ICON
from .compile import digest


def _file_stamp(path):
    stat=path.stat(follow_symlinks=False)
    return (stat.st_dev,stat.st_ino,stat.st_mode,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)


def _directory_table(objects):
    if not objects:
        return ''
    files=[]
    for obj in objects:
        cells=[obj.get('relative_path') or obj.get('name') or '',
               obj.get('size') if obj.get('size') is not None else '—',
               obj.get('modified') or '—',obj.get('created') or '—']
        files.append('<tr>'+''.join('<td>'+_text(cell)+'</td>' for cell in cells)+'</tr>')
    return ('<details class="mc-file-facts-disclosure"><summary>目录文件详情（已记录 '
        +str(len(files))+' 项）</summary><table class="mc-file-facts-table"><thead><tr>'
        +''.join('<th>'+label+'</th>' for label in ['文件名','字节大小','修改时间','创建时间'])
        +'</tr></thead><tbody>'+''.join(files)+'</tbody></table></details>')


def _payload_stamp(catalog):
    """Catalog payloads may be sharded (a directory), not a single .json file."""
    base=Path(catalog)/'payloads'
    for name in ('download_file_metadata.json','download_file_metadata/index.json'):
        path=base/name
        if path.exists():
            return _file_stamp(path)
    raise FileNotFoundError(str(base/'download_file_metadata'))


@lru_cache(maxsize=8)
def _catalog_store(catalog):
    from .store import CatalogStore
    return CatalogStore(catalog)


@lru_cache(maxsize=4096)
def _facts_document(catalog,revision,reference):
    """One deepcopy per distinct directory reference, not per rendered entry."""
    return _catalog_store(catalog).file_facts(json.loads(reference))


@lru_cache(maxsize=4096)
def _saved_directory_table(catalog,manifest_stamp,payload_stamp,reference):
    # Cache the immutable rendered string, not a mutable/deepcopied directory
    # tree per offer. File identity is checked again before every cache hit.
    saved=_facts_document(catalog,_catalog_store(catalog).revision,reference)
    return _directory_table(saved.get('descendant_files') or saved.get('files') or [])


def _facts(entry):
    sections=[]
    # This is a presentation policy, not deletion of archived source evidence.
    for facts in ([] if entry.get('source_id') == 'mcarc_static' else entry.get('file_facts') or []):
        own=facts.get('item') or {}
        rows=[]
        if facts.get('raw_version'):rows.append(('来源原编号',facts['raw_version']))
        for key,label in [('name','文件名'),('size','字节大小'),('modified','修改时间'),('created','创建时间')]:
            if own.get(key) not in (None,''):rows.append((label,own[key]))
        if own.get('type') in ('folder','collection'):
            rows.append(('类型','目录入口，不代表单文件'))
        if rows:
            sections.append('<dl class="mc-file-fact-list">'+''.join(
                '<dt>'+_text(label)+'</dt><dd>'+_text(value)+'</dd>' for label,value in rows)+'</dl>')
        directory=''
        if facts.get('files_ref') and __import__('os').environ.get('MINECRAFT_CATALOG'):
            catalog=Path(__import__('os').environ['MINECRAFT_CATALOG']).resolve()
            directory=_saved_directory_table(str(catalog),_file_stamp(catalog/'manifest.json'),
                _payload_stamp(catalog),
                json.dumps(facts['files_ref'],sort_keys=True))
        if facts.get('files'):
            directory=_directory_table(facts['files'])
        if directory:
            sections.append(directory)
    if entry.get('password'):sections.append('<p>提取码：<code>'+_text(entry['password'])+'</code></p>')
    if entry.get('access')=='donation_required':sections.append('<p>此来源需按上游要求捐赠后访问。</p>')
    return '<div class="mc-file-facts">'+''.join(sections)+'</div>' if sections else ''


def _text(value):
    value=escape(str(value),quote=False)
    return re.sub(r'([\\\[\]_*`|])',lambda m:'&#'+str(ord(m[0]))+';',value)


def _directory_caption(entry):
    """目录分享必须能认出来：用真实文件夹名，没有就用「全版本目录」。

    目录入口不是单文件，原来一律显示「下载」，同一页会出现几十个完全一样的按钮。
    """
    if str(entry.get('scope') or '') not in ('directory','folder'):
        return str(entry.get('label') or '')
    label=str(entry.get('label') or '').strip()
    if label and label != '下载':
        return label
    for facts in entry.get('file_facts') or []:
        item=facts.get('item') or {}
        name=str(item.get('name') or '').strip()
        if name:
            return name
    return '全版本目录'


def _variant_token(entry):
    """Short distinguisher for files that share one caption (clone/compressed/arch)."""
    import re
    for facts in entry.get('file_facts') or []:
        name=str((facts.get('item') or {}).get('name') or '')
        if not name:continue
        stem=name.rsplit('.',1)[0]
        stem=re.sub(r'^minecraft[- ]*','',stem,flags=re.I)
        stem=re.sub(r'^\d+(?:\.\d+)+[-_ ]*','',stem)
        stem=re.sub(r'^(?:PEB|PE)[-_ ]*\d+(?:\.\d+)*[-_ ]*','',stem,flags=re.I)
        return stem.strip('-_ ')
    return ''


def _button(entry,caption=None):
    """All identities and targets are supplied by the data compiler."""
    if entry.get('catalog_visible') is False:
        return '_此来源入口尚未确认；原始记录保留在目录中。_'
    caption=caption or _directory_caption(entry)
    attrs={'class':'md-button mc-button mc-has-dlc',
           'data-presentation-id':entry['presentation_id'],
           'data-offer-ids':' '.join(entry['offer_ids']),
           'data-source-id':entry['source_id']}
    key=escape(entry['count_key'],quote=True)
    counter=('<span class="dlc" data-search-exclude data-k="'+key+'" data-n="0" '
             'title="本站统计的下载次数">'+DLC_ICON+'<span class="dlc-n">0</span></span>')
    if not entry.get('counted',True):
        counter='';attrs['class']='md-button mc-button'
    options=entry.get('delivery_options') or []
    if options:
        items=[]
        for option in options:
            row={**attrs,'href':option['url'],'class':'dl-opts__item md-button mc-button mc-has-dlc'}
            attr=' '.join(name+'="'+escape(str(value),quote=True)+'"' for name,value in row.items())
            items.append('<a '+attr+'>'+_text(option['label'] or caption)+' '+counter+'</a>')
        return ('<div class="dl-opts dl-opts--wide" markdown="0" data-src="'+escape(entry['href'],quote=True)+'">'
                '<button type="button" class="md-button mc-button dl-opts__btn">下载选项</button>'
                '<div class="dl-opts__menu">'+''.join(items)+'</div></div>')
    attr=' '.join(name+'="'+escape(str(value),quote=True)+'"' for name,value in {**attrs,'href':entry['href']}.items())
    return ('<p><a '+attr+'>'+_text(caption)+' '
            +counter+'</a></p>')


def render_control(entry,*,inline=False):
    if not isinstance(entry,dict) or not entry.get('offer_ids') or not entry.get('presentation_id'):
        raise ValueError('A compiled download control is required')
    text=_button(entry)
    return text.removeprefix('<p>').removesuffix('</p>') if inline else text


def render_link(entry,label=None):
    """Text-only tables/build inventories retain their existing compact layout."""
    if not isinstance(entry,dict) or not entry.get('offer_ids') or not entry.get('presentation_id'):
        raise ValueError('A compiled download control is required')
    text=_text(label or entry['label'])
    if entry.get('catalog_visible') is False:return text
    attrs={'href':entry['href'],'data-presentation-id':entry['presentation_id'],
           'data-offer-ids':' '.join(entry['offer_ids']),'data-source-id':entry['source_id'],
           'data-search-exclude':''}
    return '<a '+' '.join(k+'="'+escape(str(v),quote=True)+'"' for k,v in attrs.items())+'>'+text+'</a>'


def _first_entry(node):
    """Representative download entry for a tab branch (used for its source icon)."""
    own=node.get(None) or []
    if own:return own[0]
    for key,child in node.items():
        if key is None:continue
        found=_first_entry(child)
        if found:return found
    return {}


def _tab_logo(source,label,depth):
    """Source/网盘 icon for a tab label, same registry the legacy renderer used.

    Only real sources (depth 0) and real netdisk names get an icon; architecture
    and option tabs stay text-only so they never borrow a wrong logo.
    """
    from .. import logos
    if depth==0:
        return logos.source_logo(source)
    key=logos.netdisk_key(label)
    return logos.logo_img(key) if key else ''


def render_downloads(version):
    plan=version.get('presentation')
    if not isinstance(plan,dict) or plan.get('version_id')!=version.get('version_id'):
        raise ValueError('Sealed JSON presentation is required for rendering')
    tree=OrderedDict()
    for entry in plan['entries']:
        node=tree
        for label in entry['path']:
            node=node.setdefault(str(label),OrderedDict())
        node.setdefault(None,[]).append(entry)
    seen_facts=set()

    def render(node,path=(),depth=0):
        # The same file is offered by several sources; print its 文件信息 once per
        # version page instead of repeating it under every button.
        parts=[]
        leaf=list(node.get(None,[]))
        base=[_directory_caption(row) for row in leaf]
        counts={c:base.count(c) for c in set(base)}
        for row,caption in zip(leaf,base):
            token=_variant_token(row) if counts.get(caption,0)>1 else ''
            if token and token not in caption:
                caption=caption+' · '+token
            facts=_facts(row)
            signature=json.dumps([[(i.get('name'),i.get('size'))
                                    for i in [(f.get('item') or {})]] for f in (row.get('file_facts') or [])],
                                  ensure_ascii=False)
            if facts and signature in seen_facts:facts=''
            seen_facts.add(signature)
            parts.append(_button(row,caption)+facts)
        own='\n'.join(parts)
        children=[(label,render(child,path+(label,),depth+1)) for label,child in node.items() if label is not None]
        if not children:return own
        name='__catalog_'+digest([version['version_id'],path])[:20]
        inputs=[];labels=[];blocks=[]
        for index,(label,content) in enumerate(children,1):
            ident=name+'_'+str(index)
            entry=_first_entry(node[label])
            logo=_tab_logo(entry.get('source_id') or '',label,depth)
            inputs.append('<input type="radio" name="'+name+'" id="'+ident+'"'+(' checked="checked"' if index==1 else '')+'>')
            labels.append('<label for="'+ident+'">'+logo+''.join('&#'+str(ord(char))+';' for char in str(label))+'</label>')
            blocks.append('<div class="tabbed-block">'+content+'</div>')
        nested=('<div class="tabbed-set tabbed-alternate">'+''.join(inputs)
                +'<div class="tabbed-labels">'+''.join(labels)+'</div>'
                +'<div class="tabbed-content">'+''.join(blocks)+'</div></div>')
        return own+nested
    body=render(tree) if tree else '_暂无可用下载链接。_'
    # A block wrapper makes the revision/version identity available to an
    # independent DOM verifier without inventing another renderer-owned catalog.
    body=re.sub(r'\n\s*\n+','\n',body).strip()
    return ('<div class="mc-catalog-downloads" data-catalog-version="'+escape(version['version_id'],quote=True)+
            '">\n'+body+'\n</div>')
