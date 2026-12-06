"""Source-declared per-file facts, only in the existing fileinfo layer."""
from html import escape
import json
from .model import fmt_size


def text(value):
    if isinstance(value,(dict,list)):value=json.dumps(value,ensure_ascii=False,sort_keys=True)
    return escape(str(value),quote=True)


def file_metadata(version):
    rows=[]
    stardew=version.get('source_meta',{}).get('stardew',{})
    for package,data in stardew.get('packages',{}).items():
        label='原版' if package=='originalPackage' else '重打包'
        for file in data.get('files',[]):
            name=file.get('name') or file.get('fileName') or file.get('filename') or label
            items=[]
            for key,value in file.items():
                if value is None or value=='':continue
                labelkey={'arch':'架构','architecture':'架构','size':'大小（字节）','sha256':'SHA256','name':'文件名','fileName':'文件名','filename':'文件名'}.get(key,key)
                items.append(f'<li><strong>{labelkey}</strong>：<code>{text(value)}</code></li>')
            rows.append(f'<details class="source-file"><summary>{label} · {text(name)}</summary><ul>{"".join(items)}</ul></details>')
    seen=set()
    for offer in version.get('offers',[]):
        if offer.get('source') not in ('mcappx','mcappx_edu'):continue
        data={key:offer[key] for key in ['arch','artifact','package_id','min_os','size','sha256','md5'] if offer.get(key) not in ('',None)}
        if not data:continue
        key=json.dumps(data,ensure_ascii=False,sort_keys=True)
        if key in seen:continue
        seen.add(key)
        label=' · '.join(str(data[k]) for k in ['arch','artifact'] if data.get(k)) or '安装包'
        labels={'arch':'架构','artifact':'包型','package_id':'安装包 ID','min_os':'最低系统版本','size':'大小（字节）','sha256':'SHA256','md5':'MD5'}
        items=''.join(f'<li><strong>{labels[k]}</strong>：<code>{text(v)}</code></li>' for k,v in data.items())
        rows.append(f'<details class="source-file"><summary>MCAPPX · {text(label)}</summary><ul>{items}</ul></details>')
    for offer in version.get('offers',[]):
        metadata=offer.get('source_metadata') or {}
        if offer.get('source') not in ('iaarchive','floatingtrees','github_mcpe_archive','effently_archive') or not metadata.get('source_internal_code'):
            continue
        from .config import SOURCE_LABEL
        code=metadata['source_internal_code']
        verification=metadata.get('verification','')
        state=('包内版本与架构已核对' if 'manifest_abi_checked' in verification
               else '档案清单与来源内部版本号匹配；未逐包核验')
        state+='；未验证签名'
        data={'内部版本号':code,'架构':offer.get('arch'),'文件名':offer.get('filename_raw'),
              '大小（字节）':offer.get('size'),'SHA1':offer.get('sha1'),'MD5':offer.get('md5'),
              'SHA256':offer.get('sha256'),'核验范围':state}
        key=json.dumps(data,ensure_ascii=False,sort_keys=True)+offer['source']
        if key in seen:continue
        seen.add(key)
        items=''.join(f'<li><strong>{text(k)}</strong>：<code>{text(v)}</code></li>' for k,v in data.items() if v not in ('',None))
        label=SOURCE_LABEL.get(offer['source'],offer['source'])+' · '+str(code)
        rows.append(f'<details class="source-file"><summary>{text(label)}</summary><ul>{items}</ul></details>')
    if not rows:return ''
    return '\n\n<div class="source-files" data-search-exclude><p><strong>来源逐文件信息</strong></p>'+''.join(rows)+'</div>\n'
