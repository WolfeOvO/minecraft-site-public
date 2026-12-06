"""Semantic fingerprint for file metadata and source-version bindings."""
from pathlib import Path
import hashlib
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def fingerprint(data_dir):
    data_dir = Path(data_dir)
    path = data_dir / 'download_file_metadata.json'
    document = json.loads(path.read_text()) if path.exists() else {'entries': {}}
    from minecraft.file_metadata import missing_time_reason
    values = {'files': {url: (entry.get('item'), entry.get('files'), entry.get('descendant_files'),
                              entry.get('tree_complete'), entry.get('caption'),
                              missing_time_reason({'url':url},entry))
                        for url, entry in document.get('entries', {}).items()}}
    path = data_dir / 'source_contract.json'
    values['directory_contract'] = json.loads(path.read_text()).get('semantic_sha256') if path.exists() else None
    path = data_dir / 'release_identity_entries.json'
    values['directory_identity_entries'] = json.loads(path.read_text()) if path.exists() else []
    path = data_dir / 'mcdl_file_identities.json'
    values['source_identities'] = json.loads(path.read_text()) if path.exists() else {}
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode()).hexdigest()


if __name__ == '__main__':
    print(fingerprint(Path(sys.argv[1])))
