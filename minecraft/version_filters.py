"""Evidence-only publication dates for version-list filtering.

wiki_dates is an explicit data/wiki_dates.json mapping, or None to lazily read
config.DATA/wiki_dates.json. Exact keys are trusted; structured release-name
records may declare exact ``members``. No numeric-prefix matching, collection
date fallback or network access occurs here.
"""
from datetime import date, datetime
from functools import lru_cache
import json
from pathlib import Path
import re


@lru_cache(maxsize=4)
def _read_wiki_dates(data_path):
    try:
        value = json.loads((Path(data_path) / 'wiki_dates.json').read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _default_wiki_dates():
    # Late import respects the parent's isolated config.DATA override.
    try:
        from .config import DATA
    except ImportError:
        return {}
    return _read_wiki_dates(str(DATA))


def _info(value, source):
    if not isinstance(value, str):
        return None
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            date.fromisoformat(value)
            precision = 'day'
        elif re.fullmatch(r'\d{4}-\d{2}', value):
            date.fromisoformat(value + '-01')
            precision = 'month'
        elif re.fullmatch(r'\d{4}', value):
            date(int(value), 1, 1)
            precision = 'year'
        else:
            return None
    except ValueError:
        return None
    return {'date': value, 'precision': precision, 'source': source}


def _bound(evidence, device, version):
    """Reject explicitly mismatched bindings; legacy exact-row evidence is valid."""
    if evidence.get('platform') and evidence['platform'] != device:
        return False
    if evidence.get('rawVersion') and evidence['rawVersion'] != version:
        return False
    return True


def publication_info(version: dict, wiki_dates: dict = None) -> dict:
    """Return {date, precision, source}; unknown never falls back to row.released.

    Priority: explicit unknown/conflict stop, row-bound wiki_repair evidence.date,
    exact Wiki cache (or declared exact release-name member), then Java
    manifest releaseTime. Java manifest time is NOT original game chronology
    when an older verified Wiki date exists. precision may be day/month/year.
    """
    unknown = {'date': '', 'precision': 'unknown', 'source': ''}
    dev, name = version.get('device', ''), version.get('v', '')
    meta = version.get('meta') or {}
    evidence = (meta.get('wiki_repair') or {}).get('evidence') or {}
    if not _bound(evidence, dev, name):
        return unknown
    if evidence.get('date_conflict') or evidence.get('presentation_date_unknown'):
        return unknown
    if evidence.get('date'):
        return _info(evidence['date'], 'wiki_repair.evidence.date') or unknown
    if wiki_dates is None:
        wiki_dates = _default_wiki_dates()
    records = (wiki_dates or {}).get(dev) or {}
    record = records.get(name)
    if isinstance(record, str):
        info = _info(record, 'wiki_dates.exact')
        if info:
            return info
    elif isinstance(record, dict):
        if record.get('date_conflict') or record.get('presentation_date_unknown'):
            return unknown
        if _bound(record, dev, name):
            info = _info(record.get('date'), 'wiki_dates.exact')
            if info:
                return info
    # A release-name date is not inherited by similarly numbered builds.
    matches = []
    for record in records.values():
        if not isinstance(record, dict) or name not in record.get('members', []):
            continue
        if record.get('platform', dev) != dev or record.get('date_conflict') or record.get('presentation_date_unknown'):
            continue
        info = _info(record.get('date'), 'wiki_dates.member')
        if info:
            matches.append(info)
    if matches:
        return matches[0] if len({i['date'] for i in matches}) == 1 else unknown
    if dev == 'java':
        for manifest in (meta, meta.get('mojang') or {}):
            value = manifest.get('releaseTime')
            if not isinstance(value, str):
                continue
            try:
                parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
                if 'T' not in value:
                    continue
            except ValueError:
                continue
            return _info(parsed.date().isoformat(), 'mojang.manifest.releaseTime') or unknown
    return unknown
