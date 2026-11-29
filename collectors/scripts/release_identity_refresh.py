"""Offline identity replay; all six inputs succeed before atomic replacement."""
from pathlib import Path
import json
import hashlib
import os
import tempfile
from audit_release_identity import audit_platform, PLATFORMS

POLICY = 'exact platform/channel Wiki release or development-build presentation; preserve raw identity and complete offers; no byte equality'


def refresh_identity(data, entries_path, current_bindings_path=None):
    data, entries_path = Path(data), Path(entries_path)
    if not entries_path.exists():
        return {'enabled': False, 'reason': 'no_verified_exact_platform_entries'}
    entries = json.loads(entries_path.read_text())
    bindings = None
    inputs = {'wiki_entries_sha256': hashlib.sha256(entries_path.read_bytes()).hexdigest()}
    if current_bindings_path is None and (data / 'wiki_identity_bindings.json').exists():
        current_bindings_path = data / 'wiki_identity_bindings.json'
    if current_bindings_path is not None:
        binding_path = Path(current_bindings_path)
        bindings = json.loads(binding_path.read_text())
        inputs['current_bindings_sha256'] = hashlib.sha256(binding_path.read_bytes()).hexdigest()
    mapping = {'schema_version': 1, 'policy': POLICY, 'inputs': inputs, 'groups': []}
    counts = {}
    for dev in PLATFORMS:
        path = data / (dev + '.json')
        raw = path.read_bytes()
        result = audit_platform(dev, json.loads(raw)['versions'], entries,
                                current_bindings=bindings if dev == 'android' else None)
        mapping['groups'].extend(result['groups'])
        inputs[dev + '_sha256'] = hashlib.sha256(raw).hexdigest()
        counts[dev] = result['counts']
    target = data / 'release_relations.json'
    text = json.dumps(mapping, ensure_ascii=False, indent=2) + '\n'
    if target.exists() and target.read_text() == text:
        return {'enabled': True, 'changed': False, 'groups': len(mapping['groups'])}
    metadata = (target if target.exists() else entries_path).stat()
    fd, name = tempfile.mkstemp(prefix='.release-relations.', dir=data)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(text)
            stream.flush()
            current = os.fstat(stream.fileno())
            if (current.st_uid, current.st_gid) != (metadata.st_uid, metadata.st_gid):
                os.fchown(stream.fileno(), metadata.st_uid, metadata.st_gid)
            os.fchmod(stream.fileno(), metadata.st_mode & 0o777)
            os.fsync(stream.fileno())
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return {'enabled': True, 'changed': True, 'groups': len(mapping['groups']), 'platforms': counts}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('/data/minecraft-sources/data'))
    parser.add_argument('--entries', type=Path, default=Path('/data/minecraft-sources/data/release_identity_entries.json'))
    parser.add_argument('--current-bindings', type=Path)
    args = parser.parse_args()
    print(json.dumps(refresh_identity(args.data, args.entries, args.current_bindings), ensure_ascii=False))
