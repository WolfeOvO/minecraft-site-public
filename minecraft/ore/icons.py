from pathlib import Path
import xml.etree.ElementTree as ET
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor
ICONS=Path(__file__).resolve().parents[2]/'docs/assets/ore/icons'
def render_icon(name):
 p=ICONS/(name+'.svg')
 if not p.is_file():raise ValueError('Unknown icon: '+name)
 return p.read_text()
class IconPattern(InlineProcessor):
 def handleMatch(self,m,data):
  svg=ET.fromstring(render_icon(m[1]))
  for node in svg.iter():node.tag=node.tag.split('}')[-1]
  svg.set('aria-hidden','true');svg.set('focusable','false');svg.set('class','ore-inline-icon')
  span=ET.Element('span',{'class':'twemoji'});span.append(svg);return span,m.start(0),m.end(0)
class Icons(Extension):
 def extendMarkdown(self,md):md.inlinePatterns.register(IconPattern(r':material-([a-z0-9-]+):',md),'ore_icons',175)
