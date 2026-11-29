"""四源清单采集器；不下载游戏包。"""
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

IPA_URL = 'https://api.github.com/repos/YoVariable/minecraft_ios/releases?per_page=100&page=1'


def atomic_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=1)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def next_link(headers):
    link = next((str(value) for key, value in headers.items() if key.lower() == 'link'), '')
    links = []
    for part in link.split(','):
        match = re.search(r'<([^>]+)>\s*;.*?rel\s*=\s*"([^"]+)"', part)
        if match and 'next' in match[2].split():
            links.append(match[1])
    if len(links) > 1 or ('next' in link and not links):
        raise RuntimeError('malformed/duplicate next Link')
    return links[0] if links else None


def validate_ipa(snapshot):
    if not snapshot.get('complete') or not snapshot.get('terminal_confirmed') or not snapshot.get('pages'):
        raise RuntimeError('IPA cache is not a complete terminal snapshot')
    ids = set()
    releases = []
    expected = IPA_URL
    for page in snapshot['pages']:
        if page.get('url') != expected or page.get('status') != 200 or not isinstance(page.get('releases'), list):
            raise RuntimeError('invalid IPA page envelope')
        for release in page['releases']:
            if not isinstance(release, dict) or not isinstance(release.get('id'), int) or release['id'] in ids or not isinstance(release.get('assets'), list):
                raise RuntimeError('invalid or duplicate release')
            ids.add(release['id'])
            releases.append(release)
        expected = next_link(page.get('headers', {}))
    if expected is not None or not releases or releases != snapshot.get('releases'):
        raise RuntimeError('IPA incomplete or inconsistent aggregate')
    return snapshot


def collect_ipa(fetch, cache_file, max_pages=100):
    """整套原子提交；任何页失败只读经验证的完整旧 cache，无旧 cache 则抛错。"""
    cache_file = Path(cache_file)
    try:
        if not isinstance(max_pages, int) or max_pages < 1:
            raise RuntimeError('max_pages must be a positive explicit limit')
        url = IPA_URL
        pages = []
        visited = set()
        while url:
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or parsed.netloc != 'api.github.com' or parsed.path != '/repos/YoVariable/minecraft_ios/releases':
                raise RuntimeError('unsafe IPA pagination URL')
            if url in visited or len(pages) >= max_pages:
                raise RuntimeError('IPA cycle or max_pages exceeded before terminal page')
            visited.add(url)
            response = fetch(url)
            if response.get('status') != 200 or not isinstance(response.get('releases'), list):
                raise RuntimeError('IPA page HTTP/schema failure')
            pages.append(dict(response, url=url))
            url = next_link(response.get('headers', {}))
        result = {'complete': True, 'terminal_confirmed': True, 'pages': pages,
                  'releases': [release for page in pages for release in page['releases']]}
        validate_ipa(result)
        atomic_json(cache_file, result)
        return result
    except Exception as error:
        if cache_file.exists():
            try:
                old = validate_ipa(json.loads(cache_file.read_text(encoding='utf-8')))
                return dict(old, fallback_to_complete_cache=True, refresh_error=str(error))
            except Exception:
                pass
        raise RuntimeError('IPA full snapshot refresh failed: ' + str(error)) from error


def strip_jsonc(text):
    # 字符串内的 https:// 和转义双引号必须保留。
    token = re.compile(r'"(?:\\.|[^"\\])*"|/\*[\s\S]*?\*/|//[^\r\n]*')
    return token.sub(lambda match: match[0] if match[0].startswith('"') else '', text)


def load_source(cache_root, source):
    cache_root = Path(cache_root)
    def read(relative):
        return json.loads((cache_root / relative).read_text(encoding='utf-8'))
    if source == 'spectro':
        return {'complete': True,
                'groups': json.loads(strip_jsonc((cache_root / 'spectro/bedrock_versions.json').read_text(encoding='utf-8'))),
                'data_url': 'https://raw.githubusercontent.com/Spectrollay/data/main/minecraft_repository/bedrock_versions.json',
                'access_policy': 'SharePoint ACL not inferred from frontend policy',
                'frontend_policy': {'status': 'donation_required', 'scope': 'upstream_frontend_only',
                                    'function': 'checkIfDonate',
                                    'source': 'Spectrollay/minecraft_repository/javascript/download_index_version.js'}}
    if source == 'nullatom':
        paths = ['/Minecraft/Android', '/Minecraft/Android/x64_v8a', '/Minecraft/iOS', '/Minecraft/UWP', '/Minecraft/UWP/Beta', '/Minecraft/UWP/Others']
        directories = {path: read('nullatom/' + path.strip('/').replace('/', '_') + '.json') for path in paths}
        if any(j.get('code') != 200 or not isinstance(j.get('list'), list) or j.get('path') != path for path, j in directories.items()):
            raise RuntimeError('incomplete NullAtom directory snapshot')
        return {'complete': True, 'directories': directories}
    if source == 'iaarchive':
        meta = read('iaarchive/meta.json')
        if not isinstance(meta.get('files'), list):
            raise RuntimeError('invalid IA metadata')
        return {'complete': True, 'metadata': meta}
    if source == 'ipaarchive':
        return validate_ipa(read('ipaarchive/complete.json'))
    raise ValueError(source)


def collect_snapshot(cache_root=None, snapshot_path=None):
    """默认部署 BASE/cache；不引用审计目录，完整解析后才原子写 snapshot。"""
    base = Path(__file__).resolve().parent.parent
    cache_root = Path(cache_root) if cache_root is not None else base / 'cache'
    snapshot_path = Path(snapshot_path) if snapshot_path is not None else cache_root / 'archives/snapshot.json'
    snapshot = {'schema': 1, 'private_evidence': True}
    for source in ['spectro', 'nullatom', 'iaarchive', 'ipaarchive']:
        snapshot[source] = load_source(cache_root, source)
    atomic_json(snapshot_path, snapshot)
    return snapshot


def refresh_ipa(session, cache_root, max_pages=100):
    def fetch(url):
        response = session.get(url, timeout=60)
        response.raise_for_status()
        return {'status': response.status_code, 'headers': dict(response.headers), 'releases': response.json()}
    return collect_ipa(fetch, Path(cache_root) / 'ipaarchive/complete.json', max_pages=max_pages)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='从生产缓存固化私有四源 snapshot；不下载游戏包')
    parser.add_argument('--cache-root', type=Path)
    parser.add_argument('--snapshot', type=Path)
    args = parser.parse_args()
    result = collect_snapshot(args.cache_root, args.snapshot)
    print(json.dumps({'schema': result['schema'], 'sources': [k for k in result if isinstance(result[k], dict)]}))
