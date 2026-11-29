"""Progressive enhancement of explicitly annotated major-list versions only."""


def present_layout(soup):
    """Group complete sibling entries without moving dividers or copying content."""
    for entry in soup.select('section.ore-version-entry'):
        if 'ore-version-entries' in entry.parent.get('class', []):
            continue
        grid = soup.new_tag('div', attrs={
            'class': 'ore-version-entries', 'data-version-layout': '',
            'data-filter-group': '',
        })
        entry.insert_before(grid)
        node = entry
        while node is not None:
            if getattr(node, 'name', None) and (
                node.name != 'section' or 'ore-version-entry' not in node.get('class', [])
            ):
                break
            nxt = node.next_sibling
            grid.append(node.extract())
            node = nxt
    for group in soup.select('ul[data-filter-group],ol[data-filter-group]'):
        if group.select_one(':scope > li.ore-version-entry'):
            group['class'] = list(dict.fromkeys(group.get('class', []) + ['ore-version-placeholder-grid']))
    for title in soup.select('.admonition > .admonition-title'):
        if title.get_text(' ', strip=True).startswith('更新资料（Minecraft Wiki）'):
            topics = title.parent.find(['ul', 'ol'], recursive=False)
            if topics:
                topics['class'] = list(dict.fromkeys(topics.get('class', []) + ['ore-update-topics']))


def present_filters(soup, page):
    """Move (never copy) heading sibling ranges, leaving unmarked H2 dividers out.

    Invoke after present_page and before serialization. H3 version headings under
    a divider are supported; ordinary nested detail H3 stays with its H2 entry.
    All metadata is supplied by the generator, never parsed from prose here.
    """
    if page.kind != 'major':
        return
    if soup.select_one('[data-ore-filters]'):
        present_layout(soup)
        return
    headings = soup.select('h2[data-filter-version],h3[data-filter-version],h4[data-filter-version]')
    placeholders = soup.select('span.ore-filter-placeholder[data-filter-version]')
    if not headings and not placeholders:
        return
    for marker in placeholders:
        item = marker.find_parent('li')
        if item is None:
            continue
        item['class'] = list(dict.fromkeys(item.get('class', []) + ['ore-version-entry']))
        for key in ('version', 'date', 'channel', 'date-source'):
            item['data-filter-' + key] = marker.get('data-filter-' + key, '')
        group = item.find_parent(['ul', 'ol'])
        if group:
            group['data-filter-group'] = ''
            divider = group.find_previous_sibling(['h2','h3','h4'])
            if divider and not divider.has_attr('data-filter-version'):
                divider['data-filter-group-heading'] = ''
    for heading in headings:
        if heading.find_parent('section', class_='ore-version-entry'):
            continue
        level = int(heading.name[1])
        entry = soup.new_tag('section', attrs={'class': 'ore-version-entry'})
        for key in ('version', 'date', 'channel', 'date-source'):
            entry['data-filter-' + key] = heading.get('data-filter-' + key, '')
        heading.insert_before(entry)
        node = heading
        while node is not None:
            nxt = node.next_sibling
            entry.append(node.extract())
            if nxt is not None and getattr(nxt, 'name', None):
                name = nxt.name
                if nxt.has_attr('data-filter-group-heading') or nxt.has_attr('data-filter-group'):
                    break
                if nxt.has_attr('data-filter-version') or (name in ('h1','h2','h3','h4','h5','h6') and int(name[1]) <= level):
                    break
                # A following wrapper already produced in an earlier invocation.
                if 'ore-version-entry' in nxt.get('class', []):
                    break
            node = nxt
    toolbar = soup.new_tag('div', attrs={'class':'ore-version-filters','data-ore-filters':'','data-version-filters':'','data-filter-platform':getattr(page,'platform','') or '', 'role':'region','aria-label':'筛选版本','hidden':''})
    for field, label in (('year','发布年份'),('month','发布月份'),('channel','发布渠道')):
        group = soup.new_tag('label', attrs={'class':'ore-version-filters__field'})
        caption=soup.new_tag('span'); caption.string=label; group.append(caption)
        select=soup.new_tag('select', attrs={'data-filter-control':field,'aria-label':label})
        group.append(select); toolbar.append(group)
    reset=soup.new_tag('button',attrs={'class':'ore-button ore-version-filters__reset','type':'button','data-filter-reset':''})
    reset.string='重置筛选'; toolbar.append(reset)
    status=soup.new_tag('p',attrs={'class':'ore-version-filters__status','role':'status','aria-live':'polite','aria-atomic':'true','data-filter-status':''})
    toolbar.append(status)
    # Top of the list, preceding even an initial no-package divider.
    first = soup.select_one('.ore-version-entry')
    if first is None:
        return
    if first.name == 'li':
        first = first.find_parent(['ul', 'ol'])
    first.insert_before(toolbar)
    empty=soup.new_tag('p',attrs={'class':'ore-version-filters__empty','data-filter-empty':'','hidden':''})
    empty.string='没有符合条件的版本。请调整条件或重置筛选。'
    toolbar.insert_after(empty)
    present_layout(soup)
