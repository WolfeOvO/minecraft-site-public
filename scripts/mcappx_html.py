"""Convert any remaining raw MCAPPX anchor, including hand-written tool pages."""
import html
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from minecraft.mcappx_entry import is_node, landing_for

ANCHOR = re.compile(r'(<a\b[^>]*\bhref\s*=\s*"([^"]+)"[^>]*>)(.*?)(</a\s*>)',re.I|re.S)

def convert(text):
    def replace(m):
        original=html.unescape(m[2])
        if not is_node(original):return m[0]
        page=landing_for(original)
        if not page:
            # Keep metadata in a non-clickable element, never send users home.
            return '<span title="上游下载入口待确认">'+m[3]+'</span>'
        tag=m[1].replace(m[2],html.escape(page,quote=True),1)
        if 'data-original-url=' not in tag:
            tag=tag[:-1]+' data-original-url="'+html.escape(original,quote=True)+'" title="MCAPPX 源站下载页：需在源站选择架构与节点">'
        body=m[3]
        if re.search(r'\bmc-button\b',tag):
            body=re.sub(r'(^\s*)(?:下载(?:通道\s*\d+)?|去源站下载)(?=\s|<|$)',r'\1去源站下载',body,count=1)
        elif '源站页' not in body:
            body+='（源站页）'
        return tag+body+m[4]
    return ANCHOR.sub(replace,text)
