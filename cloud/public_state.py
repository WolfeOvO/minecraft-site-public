"""Export public reproducible metadata without authentication or expiring targets.

Opaque redirect identities survive as resource-bound digests. Stable public share
passwords are metadata, not account credentials. No values are printed in reports.
"""
from collections import Counter
from pathlib import Path
import gzip
import hashlib
import json
import re
from urllib.parse import parse_qs, parse_qsl, urlsplit

SECRET_KEYS = {'access_token', 'refresh_token', 'authorization', 'cookie', 'stoken',
               'share_token', 'client_secret', 'api_key', 'secret'}
SIGNED_QUERY = {'sign', 'signature', 'auth_key', 'access_token', 'token', 'expires',
                'p1', 'p2', 'p3', 'p4', 'sig', 'x-amz-signature', 'x-amz-credential',
                'x-amz-security-token', 'x-goog-signature', 'x-goog-credential'}
URL = re.compile(r'(?:https?:)?//[^\s<>"\'\\]+')


def sha(value):
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def sensitive_url(value):
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return bool(parsed.username or parsed.password or
                any(k.lower() in SIGNED_QUERY for k, _v in parse_qsl(parsed.query, keep_blank_values=True)))


def public_string(value, counts):
    if not isinstance(value, str):
        return value
    if value.startswith(('https://', 'http://', '//')) and len(value) < 20000:
        try:
            parsed = urlsplit(value)
        except ValueError:
            return value
        if parsed.hostname == 'api.mc.minebbs.com' and parsed.path == '/api/v1/redirect':
            ids = parse_qs(parsed.query).get('id') or []
            if len(ids) != 1 or not ids[0].isdigit():
                raise ValueError('redirect has no exact resource identity')
            counts['ephemeral_redirect'] += 1
            return 'redacted:mcdl:' + ids[0] + ':' + sha(value)
        if sensitive_url(value):
            counts['signed_target'] += 1
            return 'redacted:signed-url:' + sha(value)
    return value


def sanitize(value):
    counts = Counter()

    def visit(item):
        if isinstance(item, dict):
            out = {}
            # Offers keep their original source resource identity rather than
            # expose an expiring file signature or invent a permanent direct URL.
            fallback = None
            if item.get('source') == 'mcdl' and sensitive_url(str(item.get('url') or '')):
                resource = (item.get('source_identity') or {}).get('resource_id')
                if resource is None:
                    resource = (item.get('source_ref') or {}).get('resource_id')
                if resource is None or not str(resource).isdigit():
                    raise ValueError('signed MCDL offer has no exact resource binding')
                fallback = 'https://mc.minebbs.com/#/resources/' + str(resource)
            for key, child in item.items():
                safe_key = public_string(key, counts)
                if safe_key in out:
                    raise ValueError('redacted object-key collision')
                if key.lower() in SECRET_KEYS and child not in ('', None, [], {}):
                    counts['secret_field:' + key.lower()] += 1
                    out[safe_key] = ''
                else:
                    out[safe_key] = visit(child)
            if fallback:
                out.update(url=fallback, kind='page', scope='source_entry',
                           public_redaction={'signed_url_sha256': sha(item['url']),
                                             'reason': 'expiring_target_replaced_by_exact_source_resource'})
            return out
        if isinstance(item, list):
            return [visit(child) for child in item]
        if isinstance(item, str):
            direct = public_string(item, counts)
            if direct != item:
                return direct
            if 'sign=' in item or 'api.mc.minebbs.com/api/v1/redirect?' in item:
                return URL.sub(lambda m: public_string(m[0], counts), item)
            return item
        return item

    clean = visit(value)
    return clean, {'redactions': sum(counts.values()), 'counts': dict(counts)}


def sanitize_bytes(name, body):
    compressed = name.endswith('.gz')
    raw = gzip.decompress(body) if compressed else body
    try:
        text = raw.decode('utf-8')
    except UnicodeError:
        return body, {'redactions': 0, 'counts': {}}
    if name.endswith(('.json', '.json.gz')):
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            # Preserve malformed upstream evidence, but still redact URL text.
            clean, report = sanitize(text)
            if not report['redactions']:
                return body, report
            assert isinstance(clean, str)
            result = clean.encode()
            return (gzip.compress(result, compresslevel=1, mtime=0) if compressed else result), report
        clean, report = sanitize(obj)
        if not report['redactions']:
            return body, report
        result = json.dumps(clean, ensure_ascii=False, separators=(',', ':')).encode()
    else:
        clean, report = sanitize(text)
        if not report['redactions']:
            return body, report
        assert isinstance(clean, str)
        result = clean.encode()
    return (gzip.compress(result, compresslevel=1, mtime=0) if compressed else result), report


def sanitize_directory(root):
    """Redact before identity compilation, never after sealing input hashes."""
    root = Path(root)
    changed = []
    for folder in ('data', 'cache', 'repairs'):
        for path in sorted((root / folder).rglob('*')):
            if not path.is_file() or path.is_symlink() or path.name.startswith('.'):
                continue
            if path.suffix not in {'.json', '.gz', '.html', '.xml', '.txt'}:
                continue
            body, report = sanitize_bytes(path.name, path.read_bytes())
            if report['redactions']:
                metadata = path.stat()
                temporary = path.with_name('.' + path.name + '.public')
                temporary.write_bytes(body)
                temporary.chmod(metadata.st_mode & 0o777)
                temporary.replace(path)
                changed.append({'path': path.relative_to(root).as_posix(), **report})
    return changed


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    report = sanitize_directory(args.root)
    print(json.dumps({'changed_files': len(report), 'redactions': sum(r['redactions'] for r in report)}))
