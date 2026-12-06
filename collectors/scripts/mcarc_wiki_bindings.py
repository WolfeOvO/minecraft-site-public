"""Pure exact MCARC early-Pocket metadata relationships, never package merging.

A source-provided article plus independently matching Android code/ABI/branch
is required for every source record. Prefixes and dates alone prove nothing.
"""
from collections import defaultdict
from copy import deepcopy
import re
from urllib.parse import unquote, urlsplit
from latest_wiki_parser import parse_infobox, parse_record


def source_title(url):
    try:
        p = urlsplit(url)
        if (p.scheme != 'https' or p.username or p.password or p.fragment or p.query):
            return ''
        if p.hostname == 'zh.minecraft.wiki' and p.path.startswith('/w/'):
            return unquote(p.path[3:]).replace('_', ' ')
        if p.hostname == 'minecraft.fandom.com' and p.path.startswith('/zh/wiki/'):
            return unquote(p.path[len('/zh/wiki/'):]).replace('_', ' ')
    except (ValueError, TypeError):
        pass
    return ''


def android_rows(text):
    rows = defaultdict(list)
    pattern = re.compile(r"^android\('([^']+)',\s*(\d+),\s*(\d+),\s*(\d+),\s*'([^']+)',\s*'([^']+)',\s*(\d+)(?:,\s*'([^']+)')?\)")
    for line_number, line in enumerate(text.splitlines(), 1):
        m = pattern.match(line)
        if m:
            branch, revision, minsdk, target, abi, title, code, name = m.groups()
            rows[code].append({'branch':branch, 'revision':revision, 'abi':abi,
                'pageLink':title, 'versionCode':code, 'minSdkVersion':minsdk,
                'targetSdkVersion':target, 'line':line_number, 'source_text':line})
    return rows


def entries_for(docs, snapshot):
    pages = snapshot.get('pages', {})
    module = pages.get('Module:Internal version/Versions', {})
    code_rows = android_rows(module.get('wikitext', ''))
    record = pages.get('基岩版版本记录', {})
    release_rows = parse_record(record.get('wikitext', ''))
    aliases = snapshot.get('redirects', {})
    normalized_pages = {t.replace('_', ' '):p for t,p in pages.items()}
    out = []
    for card in docs.get('android', {}).get('versions', []):
        raw = card.get('v', '')
        # Shape only constrains the namespace; never transforms a token into proof.
        if not re.fullmatch(r'a0\.\d+\.\d+(?:(?:-[ab]\d+)|(?:-\d+)|(?:-test\d+(?:-alt)?)|j)?', raw):
            continue
        sources = card.get('meta', {}).get('mcarc_static', {}).get('source_records', [])
        if not sources:
            continue
        resolved = []
        matches = []
        for source in sources:
            if (source.get('platform') != 'android' or source.get('edition') != 'pocket'
                    or source.get('variant') != 'ordinary' or source.get('rawVersion') != raw):
                break
            titles = set()
            for link in source.get('evidence', {}).get('wiki_links', []):
                title = source_title(link.get('url', ''))
                seen = set()
                while title in aliases and aliases[title] != title and title not in seen:
                    seen.add(title)
                    title = aliases[title]
                if title and title not in seen:
                    titles.add(title.replace('_', ' '))
            if len(titles) != 1:
                break
            title = next(iter(titles))
            page = normalized_pages.get(title, {})
            if not (page.get('revid') and page.get('wikitext') and page.get('url')):
                break
            parsed = parse_infobox(page['wikitext'])
            if parsed['edition'].lower() not in ('pocket edition', 'pocket', '携带版'):
                break
            code = str(source.get('artifact', {}).get('内部版本号', ''))
            branch = 'j' if raw.endswith('j') else 'main'
            exact = [r for r in code_rows.get(code, [])
                     if r['branch'] == branch and r['abi'] == source.get('arch')
                     and r['pageLink'].replace('_', ' ') == title]
            if not exact:
                break
            resolved.append((title, page, parsed))
            matches.append({'source_url':source.get('sourceURL'), 'artifact_code':code,
                            'arch':source.get('arch'), 'rows':deepcopy(exact)})
        else:
            if len({r[0] for r in resolved}) != 1 or len(resolved) != len(sources):
                continue
            title, page, parsed = resolved[0]
            kind = parsed['type'].strip().lower()
            channel = None
            if kind in ('build', 'beta', '测试版'):
                channel = 'beta'
            elif not kind and release_rows.get(title, {}).get('android'):
                channel = 'release'
            if not channel:
                continue
            # Reissues/J-specific dates are not the parent article's original date.
            revision_specific = bool(re.search(r'-\d+$|j$', raw))
            date = None if revision_specific else (release_rows.get(title, {}).get('android')
                    if channel == 'release' else parsed['dates'].get('android'))
            out.append({'platform':'android', 'rawVersion':raw, 'key':raw,
                'wikiTitle':title, 'url':page['url'], 'revid':page['revid'],
                'revision_time':page.get('revision_time'), 'retrieved_at':page.get('retrieved_at'),
                'channel':channel, 'date':date, 'release_name':None,
                'development_stage':'alpha',
                'evidence':['mcarc_explicit_article_and_android_code_abi_branch',
                            'version_record' if channel=='release' else 'infobox_build_type'],
                'source_relationship':{'kind':'exact_source_metadata_to_wiki',
                    'raw_token_preserved':True, 'no_merge':True, 'binary_verified':False,
                    'module_title':'Module:Internal version/Versions',
                    'module_revid':module.get('revid'), 'record_revid':record.get('revid'),
                    'artifacts':matches}})
    return out


def reviewed_entries(docs, snapshot):
    """Replay only explicit reviewed relations against unchanged source metadata."""
    import hashlib
    import json
    by_key = {(dev, v['v']): v for dev, doc in docs.items()
              for v in doc.get('versions', [])}
    out = []
    for entry in snapshot.get('source_bindings', []):
        version = by_key.get((entry.get('platform'), entry.get('rawVersion')))
        relation = entry.get('source_relationship') or {}
        if not version or not relation.get('source_metadata_sha256'):
            continue
        meta = version.get('meta') or {}
        source = {'mcarc_static': meta.get('mcarc_static'), 'mcarc': meta.get('mcarc')}
        digest = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True,
                                separators=(',', ':')).encode()).hexdigest()
        if digest != relation['source_metadata_sha256']:
            continue
        parsed = urlsplit(entry.get('url', ''))
        if (parsed.scheme != 'https' or parsed.hostname != 'zh.minecraft.wiki'
                or parsed.username or parsed.password or parsed.fragment
                or not parsed.path.startswith('/w/') or not entry.get('revid')
                or unquote(parsed.path[3:]).replace('_', ' ') != entry.get('wikiTitle', '').replace('_', ' ')):
            continue
        out.append(deepcopy(entry))
    return out
