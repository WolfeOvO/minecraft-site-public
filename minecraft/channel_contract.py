"""Pure stdlib channel audit helpers; no IO, renderer imports or URL rewriting.

HTML channels are marked download anchors (mc-button/md-button or data-k).
Tab ownership follows direct tabbed-set/content/block relationships, never the
nearest preceding label. Hrefs are HTML-decoded but otherwise kept exact.
"""
from html.parser import HTMLParser
from copy import deepcopy


class _Node:
    def __init__(self, tag='', attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def has_class(self, value):
        return value in (self.attrs.get('class') or '').split()

    def text(self):
        return ''.join(child if isinstance(child, str) else child.text()
                       for child in self.children)

    def nodes(self):
        yield self
        for child in self.children:
            if isinstance(child, _Node):
                yield from child.nodes()


class _HTML(HTMLParser):
    _VOID = frozenset('area base br col embed hr img input link meta param source track wbr'.split())

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node()
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in self._VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self._VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _children(node, *, tag=None, cls=None):
    return [child for child in node.children if isinstance(child, _Node)
            and (tag is None or child.tag == tag)
            and (cls is None or child.has_class(cls))]


def extract_channels(html_text):
    """Return one row per marked anchor, preserving order and multiplicity.

    Rows contain source (outermost tab), href, ancestors, label and count_key.
    Unlabelled/collapsed source tabs remain source='': ownership is not guessed.
    A data-k key is read from the anchor or its descendants, never another link.
    """
    parser = _HTML()
    parser.feed(html_text)
    parser.close()
    block_labels = {}
    for node in parser.root.nodes():
        if not node.has_class('tabbed-set'):
            continue
        inputs = _children(node, tag='input')
        labels = [label for group in _children(node, cls='tabbed-labels')
                  for label in _children(group, tag='label')]
        by_id = {label.attrs.get('for'): ' '.join(label.text().split())
                 for label in labels if label.attrs.get('for')}
        names = [by_id.get(item.attrs.get('id'), '') for item in inputs]
        if not inputs:
            names = [' '.join(label.text().split()) for label in labels]
        blocks = [block for content in _children(node, cls='tabbed-content')
                  for block in _children(content, cls='tabbed-block')]
        for index, block in enumerate(blocks):
            if index < len(names) and names[index]:
                block_labels[block] = names[index]

    rows = []

    def visit(node, ancestors):
        if node in block_labels:
            ancestors = ancestors + [block_labels[node]]
        if node.tag == 'a' and node.attrs.get('href'):
            keys = [child.attrs['data-k'] for child in node.nodes()
                    if child.attrs.get('data-k')]
            if node.has_class('mc-button') or node.has_class('md-button') or keys:
                rows.append({'source': ancestors[0] if ancestors else '',
                             'href': node.attrs['href'], 'ancestors': list(ancestors),
                             'label': ' '.join(node.text().split()),
                             'count_key': keys[0] if keys else ''})
        for child in _children(node):
            visit(child, ancestors)

    visit(parser.root, [])
    return rows


def compare_channels(expected_rows, html_text):
    """Audit exact source labels and hrefs as a multiset, without URL repair.

    Expected rows require source/href; optional required_ancestors (or ancestors)
    is an ordered subsequence of tab labels. All extracted sources participate:
    extra includes channels from sources not requested by expected_rows.
    A wrong_source/wrong_ancestors row is also missing; misplaced actuals remain
    extra. Maximum matching prevents unconstrained duplicates stealing a slot
    from a constrained duplicate. No provider-level deduplication occurs.
    """
    expected = deepcopy(list(expected_rows))
    actual = extract_channels(html_text)
    def ancestors_match(row, item):
        required = row.get('required_ancestors', row.get('ancestors', []))
        if isinstance(required, str):
            required = [required]
        remaining = iter(item['ancestors'])
        return all(any(label == candidate for candidate in remaining)
                   for label in (required or []))

    choices = [[i for i, item in enumerate(actual)
                if item['source'] == row['source'] and item['href'] == row['href']
                and ancestors_match(row, item)] for row in expected]
    assigned = {}

    def assign(index, seen):
        for slot in choices[index]:
            if slot in seen:
                continue
            seen.add(slot)
            if slot not in assigned or assign(assigned[slot], seen):
                assigned[slot] = index
                return True
        return False

    for index in range(len(expected)):
        assign(index, set())
    pairs = {index: slot for slot, index in assigned.items()}
    matched = [{'expected': row, 'actual': actual[pairs[index]]}
               for index, row in enumerate(expected) if index in pairs]
    missing = [row for index, row in enumerate(expected) if index not in pairs]
    wrong_source = []
    wrong_ancestors = []
    for row in missing:
        candidates = [item for item in actual if item['href'] == row['href']
                      and item['source'] != row['source']]
        if candidates:
            wrong_source.append({'expected': row, 'actual': candidates})
        candidates = [item for item in actual if item['href'] == row['href']
                      and item['source'] == row['source'] and not ancestors_match(row, item)]
        if candidates:
            wrong_ancestors.append({'expected': row, 'actual': candidates})
    extra = [item for i, item in enumerate(actual) if i not in assigned]
    return {'ok': not missing and not extra, 'missing': missing,
            'wrong_source': wrong_source, 'wrong_ancestors': wrong_ancestors,
            'extra': extra, 'matched': matched, 'actual': actual}


def catalog_channels(document, source=None):
    """Project raw versions/directories offers without merging or mutation.

    source is an exact raw source code, not an HTML display label. Every offer
    with a nonempty url emits a row, including duplicate hrefs/providers/owners.
    owner is raw v (directories: branch); owner_kind/owner_index/offer_index
    distinguish repeated raw records. owner_metadata is the full owner except
    offers; offer is a deep copy retaining object IDs and all source evidence.
    Explicit scope wins, otherwise kind=directory or a directory owner gives
    directory scope; remaining version offers are file scope. No identity or
    version-number canonicalization is performed.
    """
    rows = []
    for collection, owner_kind in (('versions', 'version'), ('directories', 'directory')):
        for owner_index, owner in enumerate(document.get(collection) or []):
            for offer_index, offer in enumerate(owner.get('offers') or []):
                if not offer.get('url') or (source is not None and offer.get('source') != source):
                    continue
                scope = offer.get('scope')
                if not scope:
                    scope = ('directory' if owner_kind == 'directory'
                             or offer.get('kind') == 'directory' else 'file')
                rows.append({
                    'owner': owner.get('v' if owner_kind == 'version' else 'branch', ''),
                    'owner_kind': owner_kind, 'owner_index': owner_index,
                    'offer_index': offer_index,
                    'owner_metadata': deepcopy({k: v for k, v in owner.items() if k != 'offers'}),
                    'source': offer.get('source') or '',
                    'provider': offer.get('provider') or '',
                    'arch': offer.get('arch') or '', 'scope': scope,
                    'href': offer['url'], 'offer': deepcopy(offer),
                })
    return rows
