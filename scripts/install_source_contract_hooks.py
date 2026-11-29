"""Idempotent hook text transforms for the existing server-owned data pipeline.

No runtime data is read or embedded. Installation is an explicit operator action;
this module does not migrate collectors, start jobs or change service settings.
"""
from pathlib import Path
import argparse
import os
import tempfile


def hot_sync(text):
    command = ('/usr/bin/python3 "$DEP/scripts/refresh_source_contract.py" --data "$ROOT/data" '
               '--output "$ROOT/data/source_contract.json" >>"$LOG" 2>&1 || exit 1\n')
    for label in ('BEFORE', 'AFTER'):
        seam = 'META_' + label + '=$(/usr/bin/python3 "$DEP/scripts/metadata_caption_sig.py" "$ROOT/data")'
        if command + seam not in text:
            if text.count(seam) != 1:
                raise ValueError('hot-sync fingerprint seam missing or ambiguous: ' + label)
            text = text.replace(seam, command + seam)
    return text


def deploy(text):
    command = ('.venv/bin/python scripts/refresh_source_contract.py --data /data/minecraft-sources/data '
               '--output /data/minecraft-sources/data/source_contract.json >> "$LOG" 2>&1\n')
    seam = '.venv/bin/python -m minecraft.build >> "$LOG" 2>&1\n'
    if command + seam not in text:
        if text.count(seam) != 1:
            raise ValueError('generation seam missing or ambiguous')
        text = text.replace(seam, command + seam)
    audit = ('log "audit per-version source channels"\n.venv/bin/python scripts/verify_source_channels.py '
             '--data /data/minecraft-sources/data --site /opt/1panel/www/sites/mc.wolfeovo.top/index '
             '--redirects /data/minecraft-sources/cache/mcdl_redirects.json '
             '--output /data/minecraft-sources/logs/source-channels.json >> "$LOG" 2>&1\n')
    seam = 'log "done"\n'
    if audit + seam not in text:
        if text.count(seam) != 1:
            raise ValueError('publication completion seam missing or ambiguous')
        text = text.replace(seam, audit + seam)
    return text


def fingerprint(text):
    extra = ("    path = data_dir / 'source_contract.json'\n"
             "    values['directory_contract'] = json.loads(path.read_text()).get('semantic_sha256') if path.exists() else None\n"
             "    path = data_dir / 'release_identity_entries.json'\n"
             "    values['directory_identity_entries'] = json.loads(path.read_text()) if path.exists() else []\n")
    seam = "    path = data_dir / 'mcdl_file_identities.json'\n"
    if extra + seam not in text:
        if text.count(seam) != 1:
            raise ValueError('metadata identity fingerprint seam missing or ambiguous')
        text = text.replace(seam, extra + seam)
    return text


def replace_file(path, transform):
    before = path.read_text()
    after = transform(before)
    if before == after:
        return False
    info = path.stat()
    fd, temp = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), info.st_mode & 0o7777)
            if os.geteuid() == 0:
                os.fchown(stream.fileno(), info.st_uid, info.st_gid)
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        if path.read_text() != before:
            raise RuntimeError('target changed during hook preparation')
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--sources', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    for path, transform in ((args.project / 'deploy.sh', deploy),
                            (args.project / 'scripts/metadata_caption_sig.py', fingerprint),
                            (args.sources / 'scripts/hot_sync.sh', hot_sync)):
        before = path.read_text()
        changed = transform(before) != before
        if args.apply and changed:
            replace_file(path, transform)
        print(path.name, 'updated' if changed and args.apply else 'pending' if changed else 'unchanged')


if __name__ == '__main__':
    main()
