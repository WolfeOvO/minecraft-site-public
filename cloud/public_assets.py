"""Install exact GitHub-managed presentation assets, never host snapshots."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import tarfile


def install(archive, manifest, destination, allowed=('fleet-fonts','site-assets')):
    archive, destination = Path(archive), Path(destination)
    with archive.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != manifest['sha256']:
            raise ValueError('Public assets archive digest mismatch')
    seen = set()
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        for member in members:
            rel = PurePosixPath(member.name)
            if (not member.isfile() or rel.is_absolute() or '..' in rel.parts or
                    not rel.parts or rel.parts[0] not in allowed or member.name in seen):
                raise ValueError('Unsafe public presentation asset')
            seen.add(member.name)
            expected = manifest['files'].get(member.name)
            source = tar.extractfile(member)
            assert source is not None
            body = source.read()
            if not expected or len(body) != expected['bytes'] or hashlib.sha256(body).hexdigest() != expected['sha256']:
                raise ValueError('Public presentation asset differs')
        if seen != set(manifest['files']):
            raise ValueError('Public presentation asset set differs')
        # All entries are verified before the first write. The target is a
        # run-private candidate, never a live served filesystem.
        for member in members:
            source = tar.extractfile(member)
            assert source is not None
            target = destination / member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_symlink() or not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError('Unsafe public asset destination')
            target.write_bytes(source.read())
    return len(seen)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    count = install(args.archive, json.loads(args.manifest.read_text()), args.destination)
    print('PUBLIC_PRESENTATION_ASSETS_VERIFIED', count)
