"""Byte-preserving upgrade of an already rendered version browser.

Only wrapper tags are inserted. The original content, whitespace, IDs, media
attributes and link bytes are left untouched; repeated upgrades are a no-op.
"""
from html.parser import HTMLParser


class _BrowserNodes(HTMLParser):
    def __init__(self,text):
        super().__init__(convert_charrefs=False)
        self.text=text
        self.lines=[0]
        self.lines.extend(i+1 for i,char in enumerate(text) if char=='\n')
        self.stack=[]
        self.copies=[]

    def position(self):
        line,column=self.getpos()
        return self.lines[line-1]+column

    def handle_starttag(self,tag,attrs):
        attributes=dict(attrs)
        start=self.position()
        node={'tag':tag,'classes':set((attributes.get('class') or '').split()),
              'start':start,'content':start+len(self.get_starttag_text() or ''),'children':[]}
        if self.stack:self.stack[-1]['children'].append(node)
        if 'ore-version-card-copy'in node['classes']:self.copies.append(node)
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:
            self.stack.append(node)

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if self.stack and self.stack[-1]['start']==self.position():self.stack.pop()

    def handle_endtag(self,tag):
        if not self.stack or self.stack[-1]['tag']!=tag:return
        node=self.stack.pop()
        node['end']=self.position()


def group_published_facts(text):
    """Insert the same primary/facts wrappers as the permanent renderer."""
    parser=_BrowserNodes(text)
    parser.feed(text)
    edits=[]
    for copy in parser.copies:
        if any('ore-version-card-primary'in n['classes'] for n in copy['children']):continue
        if 'end'not in copy:raise ValueError('Unclosed version copy')
        secondary=[n for n in copy['children'] if n['classes']&{'ore-version-card-range','ore-version-card-themes'}]
        start,end=copy['content'],copy['end']
        if secondary:
            split=secondary[0]['start']
            edits.extend([(start,'<span class="ore-version-card-primary">'),
                (split,'</span><span class="ore-version-card-facts">'),(end,'</span>')])
        else:
            edits.extend([(start,'<span class="ore-version-card-primary">'),(end,'</span>')])
    for offset,insert in sorted(edits,reverse=True):text=text[:offset]+insert+text[offset:]
    return text
