from pathlib import Path
from jinja2 import Environment,FileSystemLoader,select_autoescape
from markupsafe import Markup
from html import escape
import re

def nav_html(nodes,current):
 out=[]
 for n in nodes:
  if n.section:
   out.append('<li class="ore-nav-section"><span>'+escape(n.label)+'</span></li>');continue
  link=('<a href="'+escape(n.url,quote=True)+'"'+(' aria-current="page"' if n.url==current else '')+'>'+escape(n.label)+'</a>') if n.url else '<span>'+escape(n.label)+'</span>'
  if n.children:
   active=any(current.startswith(x.url) for x in n.children if x.url)
   out.append('<li><details'+(' open' if active else '')+'><summary>'+link+'</summary><ul>'+nav_html(n.children,current)+'</ul></details></li>')
  else:out.append('<li class="ore-navrow">'+link+'</li>')
 return ''.join(out)
def render_page(page,body,navigation,assets):
 env=Environment(loader=FileSystemLoader(str(Path(__file__).parent/'templates')),autoescape=select_autoescape(['html','j2']))
 title=re.search(r'</h1\s*>',body.html,re.I)
 boundary=title.end() if title else 0
 return env.get_template('page.html.j2').render(page=page,body=body,
  title_content=Markup(body.html[:boundary]),content=Markup(body.html[boundary:]),
  navigation=Markup(nav_html(navigation,page.url)),assets=assets.urls)
