"""Vendored pure baseline helpers and corrected full-header record parser. No I/O."""

import re, datetime

PLATFORMS = ("android", "ios", "windows")

def platforms(text):
    # Mobile is not desktop Windows, even inside a mixed platform label.
    text = re.sub(r'Windows (?:10 )?Mobile', '', text, flags=re.I)
    out = []
    for k, pattern in [('android', r'android|安卓'), ('ios', r'ios|ipados'), ('windows', r'windows|win32|uwp')]:
        if re.search(pattern, text, re.I):
            out.append(k)
    return out

def field(wt, name):
    head = wt.split('\n}}', 1)[0]
    match = re.search(r'(?m)^\|\s*' + re.escape(name) + r'\s*=([^\n]*(?:\n(?!\s*\||\s*}})[^\n]*)*)', head)
    return match.group(1).strip() if match else ''

def chunks(raw):
    return [s.strip() for s in re.split(r'<br\s*/?>|</br\s*>|\n', raw, flags=re.I) if s.strip()]

def parse_infobox(wt):
    internal = {k: [] for k in PLATFORMS}
    unscoped = []
    for c in chunks(field(wt, 'internal')):
        value = re.split(r'[：:]', c, maxsplit=1)[-1] if re.search(r'[：:]', c) else c
        vals = re.findall(r'(?<![\w.])\d+(?:\.\d+)+(?![\w.])', value)
        scope = platforms(c[:len(c)-len(value)])
        for k in scope:
            internal[k].extend(vals)
        if not scope and not re.search(r'[：:]', c):
            unscoped.extend(vals)
    dates = {}
    shared = None
    uncertain = []
    for c in chunks(field(wt, 'date')):
        found = re.findall(r'(\d{4})年(\d{1,2})月(\d{1,2})日', c)
        if len(found) != 1 or re.search(r'\{\{(?:cn|verify|citation needed)|[~～]', c, re.I):
            if found:
                uncertain.append(c)
            continue
        y, m, d = map(int, found[0])
        try:
            date = datetime.date(y, m, d).isoformat()
        except ValueError:
            continue
        scope = platforms(c[:c.index(found[0][0])])
        if scope:
            for k in scope:
                dates[k] = date
        elif not re.search(r"'''[^']+'''", c):
            shared = date
    if shared:
        dates.update({k: shared for k in PLATFORMS if k not in dates})
    return {'internal': internal, 'unscoped_internal': unscoped, 'dates': dates,
            'shared_date': shared, 'uncertain_dates': uncertain,
            'edition': field(wt, 'edition'), 'type': field(wt, 'type'),
            'internal_raw': field(wt, 'internal'), 'date_raw': field(wt, 'date')}

def version_key(raw, device):
    raw = str(raw).strip()
    if device == 'java':
        return raw
    if not re.fullmatch(r'\d+(?:\.\d+)+', raw):
        return raw
    parts = raw.split('.')
    if parts[0] == '1' and int(parts[1]) >= 22:
        parts = parts[1:]
    return '.'.join(str(int(x)) for x in parts)

def parse_record(wt):
    """Keep all subheaders, including those before Android; expand spans."""
    out={}
    wt=re.sub(r'<!--.*?-->','',wt,flags=re.S)
    for table in re.findall(r'\{\|.*?\n\|}',wt,re.S):
        sections=re.split(r'\n\|-',table)
        header=None;header_index=None
        for i,section in enumerate(sections):
            cells=[]
            for line in section.splitlines():
                if line.startswith('!'):cells.extend(re.split(r'!!',line[1:]))
            if any('Android' in c for c in cells):
                header=cells;header_index=i;break
        if not header:continue
        cols=[platforms(c) for c in header]
        # Historical Windows 10 Mobile is not the desktop Windows column.
        cols=[[] if re.search(r'Windows (?:10 )?Mobile',c,re.I) else scopes for c,scopes in zip(header,cols)]
        carry={}
        for raw in sections[header_index+1:]:
            cells=[]
            for line in raw.splitlines():
                if line.startswith('|') and not line.startswith('|}'):
                    cells.extend(line[1:].split('||'))
            grid={}
            for idx,(text,remaining) in list(carry.items()):
                grid[idx]=text
                if remaining<=1:del carry[idx]
                else:carry[idx]=(text,remaining-1)
            idx=0
            for text in cells:
                while idx in grid:idx+=1
                cs=re.search(r'colspan\s*=\s*[\"\']?(\d+)',text)
                rs=re.search(r'rowspan\s*=\s*[\"\']?(\d+)',text)
                span=int(cs[1]) if cs else 1
                value=text.split('|',1)[1] if cs or rs else text
                for k in range(span):
                    grid[idx+k]=value
                    if rs and int(rs[1])>1:carry[idx+k]=(value,int(rs[1])-1)
                idx+=span
            match=re.search(r'\[\[((?:基岩版|携带版)[0-9.]+)',grid.get(0,''))
            if not match:continue
            row=out.setdefault(match[1],{})
            for i,scopes in enumerate(cols,1):
                cell=grid.get(i,'');date=re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日',cell)
                if date and not re.search(r'\{\{(?:cn|verify)',cell,re.I):
                    y,mo,d=map(int,date.groups())
                    for scope in scopes:row[scope]=datetime.date(y,mo,d).isoformat()
    return out

