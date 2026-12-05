"""Resolve versioned heading/tab identities; never restore any page content."""
from collections import defaultdict
from copy import deepcopy
import re
from bs4 import BeautifulSoup


# Every id in this list is produced by the generator from a position or a hash,
# never written by hand: MkDocs' tab radios (__tabbed_<set>_<option>, and the
# channel-namespaced __channel_<16 hex>_ variant), code annotations (__code_<n>)
# and directory anchors (__directory_<hash>_<n>). Only these may disappear;
# any other anchor is page identity and must still resolve.
INTERNAL_ANCHOR = re.compile(
    r'^__(?:'
    r'(?:channel_[0-9a-f]{16}_+)?tabbed_\d+_\d+'
    r'|code_\d+'
    r'|directory_[0-9a-f]+_\d+'
    r')$')


def tab_paths(soup):
    """Return actual radio controls with full direct tab ancestry."""
    labels={};rows=[]
    for tabset in soup.select('.tabbed-set'):
        inputs=tabset.find_all('input',recursive=False)
        bar=tabset.find(class_='tabbed-labels',recursive=False)
        content=tabset.find(class_='tabbed-content',recursive=False)
        if not bar or not content:continue
        names={node.get('for'):node.get_text(' ',strip=True) for node in bar.find_all('label',recursive=False)}
        blocks=content.find_all(class_='tabbed-block',recursive=False)
        for radio,block in zip(inputs,blocks):labels[id(block)]=names.get(radio.get('id'),'')
    for tabset in soup.select('.tabbed-set'):
        bar=tabset.find(class_='tabbed-labels',recursive=False)
        if not bar:continue
        names={node.get('for'):node.get_text(' ',strip=True) for node in bar.find_all('label',recursive=False)}
        ancestors=[labels[id(node)] for node in reversed(list(tabset.parents)) if id(node) in labels]
        for radio in tabset.find_all('input',recursive=False):
            if radio.get('id') in names:
                rows.append({'id':radio.get('id'),'path':ancestors+[names[radio.get('id')]]})
            elif radio.get('id'):
                rows.append({'id':radio.get('id'),'path':ancestors})
    return rows


def render_aliases(text,contract):
    """Attach only proven aliases, refusing unknown or ambiguous owners."""
    soup=BeautifulSoup(text,'html.parser')
    return str(soup) if attach_aliases(soup,contract) else text


def attach_aliases(soup,contract):
    """Attach on an existing tree, retaining the same strict ownership checks."""
    missing=[]
    wanted=contract.get('ids') or []
    # Match BeautifulSoup.find's first-in-document-order semantics once. Large
    # pages may preserve thousands of fragments; one DOM walk per id is quadratic.
    by_id={}
    for node in soup.find_all(id=True):by_id.setdefault(node.get('id'),node)
    headings=defaultdict(list)
    from scripts.markdown_style import heading_key
    for heading in soup.find_all(re.compile(r'^h[1-6]$')):
        title=heading.get_text(' ',strip=True).replace('¶','').strip()
        headings[(int(heading.name[1]),heading_key(title))].append(heading)
    paths=defaultdict(list)
    for row in tab_paths(soup):paths[tuple(row['path'])].append(row['id'])
    known={}
    for row in contract.get('headings') or []:
        key=(int(row['level']),heading_key(str(row['text']).replace('¶','').strip()))
        matches=headings.get(key,[])
        if int(row['level'])==1 and (contract.get('headings') or [None])[0] is row:
            first=soup.find('h1')
            if first:matches=[first]  # The route contract owns this title, not a neighboring page.
        if len(matches)==1:known[row['id']]=(matches[0], 'data-anchor-target')
    for row in contract.get('tabs') or []:
        matches=paths.get(tuple(row.get('target_path',row['path'])),[])
        if len(matches)==1:
            known[row['id']]=(by_id.get(matches[0]),'data-tab-target')
        elif len(matches)>1 and row.get('occurrence') is not None and row['occurrence']<len(matches):
            known[row['id']]=(by_id.get(matches[row['occurrence']]),'data-tab-target')
    changed=False
    for ident in wanted:
        if ident in ('content','__skip'):continue  # Required by the separately checked shell.
        current=by_id.get(ident)
        target=known.get(ident)
        if current is not None:
            if target is None or current is target[0] or current.get(target[1])==target[0].get('id'):
                continue
            raise ValueError('Compatibility fragment collides with another owner: '+ident)
        if target is None:
            # MkDocs numbers tab radios and code annotations by position, so an
            # honest tab change renumbers __tabbed_N_M. Only that generated
            # shape is exempt (the same scope ore/audit.py already ignores);
            # every other missing fragment still fails the page (WOLFE-70).
            if INTERNAL_ANCHOR.match(ident):continue
            missing.append(ident);continue
        node,attribute=target
        alias=soup.new_tag('span',attrs={'id':ident,'class':'ore-anchor-alias',attribute:node.get('id',''),'aria-hidden':'true'})
        node.insert_before(alias);by_id[ident]=alias;changed=True
    if missing:raise ValueError('Unresolved compatibility fragments: '+str(missing[:20]))
    return changed
