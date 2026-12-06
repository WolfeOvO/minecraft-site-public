"""Fair, bounded historical metadata ordering without increasing HTTP budgets."""
from collections import defaultdict
from urllib.parse import urlsplit
from minecraft.metadata_providers import provider, mobile_id


def provider_scope(url):
    kind = provider(url)
    return kind + ':' + str(urlsplit(url).hostname) if kind == 'headers' else kind


def history_order(urls, entries, progress, now):
    buckets = defaultdict(list)
    seen = set()
    for url in urls:
        if isinstance(urls, dict) and urls[url].get('source') == 'mcarc_static':
            continue
        kind = provider(url)
        scope = provider_scope(url)
        if not kind or progress.get('blocked_until', {}).get(scope, 0) > now:
            continue
        identity = (kind, mobile_id(url)) if kind == 'mobile' else ('url', url)
        if identity in seen:
            continue
        seen.add(identity)
        entry = entries.get(url) or {}
        obj = entry.get('item') or {}
        if not entry.get('attempted_at'):
            priority = 0
        elif not entry.get('network_success'):
            priority = 1
        elif not (obj.get('modified') or obj.get('created')) and obj.get('type') == 'file':
            priority = 2
        else:
            priority = 3
        buckets[scope].append((priority, url))
    for scope, rows in buckets.items():
        last = progress.get('last_urls', {}).get(scope)
        order = [url for _, url in rows]
        offset = (order.index(last) + 1) % len(order) if last in order else 0
        positions = {url: (i - offset) % len(order) for i, url in enumerate(order)}
        rows.sort(key=lambda row: (row[0], positions[row[1]]))
    scopes = list(buckets)
    last = progress.get('last_provider')
    if last in scopes:
        index = scopes.index(last) + 1
        scopes = scopes[index:] + scopes[:index]
    ordered = []
    for i in range(max((len(v) for v in buckets.values()), default=0)):
        for scope in scopes:
            if i < len(buckets[scope]):
                ordered.append(buckets[scope][i][1])
    return ordered
