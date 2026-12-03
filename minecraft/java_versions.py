"""Evidence-backed Java list groups. Raw identity/channel/type/offers stay untouched.

Use display_major only for list/navigation grouping. Keep model.major_for and
version_slug for historical leaf paths. Publication dates are intentionally not
handled here: metadata reuploads are not first-publication evidence.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

@lru_cache(maxsize=1)
def _groups():
    # Project-local required input, independent of catalog DATA configuration.
    path = Path(__file__).resolve().parents[1] / 'data/java_version_groups.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema') != 1 or not data.get('development') or not data.get('special'):
        raise ValueError('Java group evidence missing or invalid: ' + str(path))
    return data


@lru_cache(maxsize=1)
def _archive_groups():
    path = Path(__file__).resolve().parents[1] / 'data/java_archive_groups.json'
    return json.loads(path.read_text())['versions']

def is_special(version: dict) -> bool:
    """Explicit evidence-backed identities, never April-1 or weekly heuristics."""
    return version['v'] in _groups()['special']

def display_major(version: dict) -> str:
    """Presentation major; unknown identities fail closed rather than guess."""
    name = version['v']
    contract = (version.get('meta') or {}).get('archive_contract')
    if contract:
        row = _archive_groups().get(name)
        if (not row or contract.get('source') != row['source']
                or contract.get('raw_version') != row['raw_version']
                or contract.get('evidence') != row['source_metadata']):
            raise ValueError('Unbound Java archive display identity: ' + name)
        return row['display_major']
    if is_special(version):
        return '特殊版本'
    # Weekly snapshots are their own year major (the platform page lists 快照 · 20XX
    # and each year needs its own index); only contract-bound archive rows above
    # override this.
    weekly = re.fullmatch(r'(\d{2})w\d{2}[a-z](?:-.*)?', name)
    if weekly:
        return f'快照 · 20{weekly[1]}'
    # Early RC/Beta-1.9 development records precede general legacy handling.
    known = _groups()['development'].get(name)
    if known:
        return known['display_major']
    if re.fullmatch(r'(?:[abc]\d[^\s]*|rd-\d+|inf-\d+)', name):
        return '远古版本'
    number = re.fullmatch(r'(\d+)\.(\d+)(?:\.\d+)?(?:(?:-snapshot-|-pre-?|-rc-?| Pre-Release | Pre-release | Release Candidate )\d+)?', name)
    if number:
        return '26.x' if number[1] == '26' else f'{number[1]}.{number[2]}'
    raise ValueError('Unresolved Java version identity: ' + repr(name))
