"""Versioned storage groups; never modify display names or historical routes."""
import re


POLICIES = {
    'android': 'android-series-v1', 'java': 'java-series-v1',
    'ios': 'ios-series-v1', 'windows': 'windows-series-v1',
    'edu_uwp': 'edu-uwp-series-v1', 'edu_win32': 'edu-win32-series-v1',
    'stardew': 'stardew-order-v1',
}


def group_for(platform, version, *, evidence):
    if platform not in POLICIES:
        raise ValueError('Unregistered platform storage policy: ' + str(platform))
    raw = version.get('v')
    if not isinstance(raw, str) or not raw or version.get('device', platform) != platform:
        raise ValueError('Invalid literal platform version')
    overrides = evidence.get('storage_overrides', {}).get(platform, {})
    if raw in overrides:
        group = overrides[raw]
        if not isinstance(group, str) or not re.fullmatch(r'[a-zA-Z0-9._-]+(?:/[a-zA-Z0-9._-]+)*', group):
            raise ValueError('Unsafe reviewed storage group')
        return group
    if platform == 'stardew':
        if not re.fullmatch(r'\d+(?:\.\d+)+(?:[^/\\]*)?', raw):
            raise ValueError('Unresolved Stardew literal identity: ' + repr(raw))
        return '1.x'
    if platform == 'java':
        special = evidence.get('special', {})
        if raw in special:
            return 'special'
        # An archive mapping carries its own source proof, not a numeric guess.
        contract = (version.get('meta') or {}).get('archive_contract')
        if contract:
            row = evidence.get('archive', {}).get(raw)
            if (not row or contract.get('source') != row.get('source')
                    or contract.get('raw_version') != row.get('raw_version')
                    or contract.get('evidence') != row.get('source_metadata')):
                raise ValueError('Unbound Java archive storage identity: ' + raw)
            return 'archive/' + str(row['display_major']).encode('utf-8').hex()
        weekly = re.fullmatch(r'(\d{2})w\d{2}[a-z]', raw)
        if weekly:
            return 'snapshots/20' + weekly[1]
        if re.fullmatch(r'(?:[abc]\d[^\s]*|rd-\d+|inf-\d+)', raw):
            # These are explicit historical lexical classes, not release math.
            return 'legacy/' + ('rd' if raw.startswith('rd-') else
                                'inf' if raw.startswith('inf-') else raw[0])
        number = re.fullmatch(r'(\d+)\.(\d+)(?:\.\d+)?(?:(?:-snapshot-|-pre-?|-rc-?| Pre-Release | Pre-release | Release Candidate )\d+)?', raw)
        if number:
            return str(int(number[1])) + '.' + str(int(number[2]))
        reviewed = evidence.get('development', {}).get(raw)
        if reviewed:
            return 'reviewed/' + str(reviewed['display_major']).encode('utf-8').hex()
    else:
        # Only observed early Android and explicit packaging suffix grammars.
        # Their storage series does not assert equivalent releases or packages.
        if platform=='android':
            number=re.fullmatch(r'a(0)\.(\d+)(?:\.\d+)+(?:j|-[1-3]|-alpha2|-test1(?:-alt)?)?(?: \[MCARC demo\])?',raw)
            if number:return number[1]+'.'+str(int(number[2]))
            number=re.fullmatch(r'(0)\.(\d+)(?:\.\d+)+\.[ab]\d+',raw)
            if number:return number[1]+'.'+str(int(number[2]))
        suffix = r'(?:\(0[12]\))?' if platform=='windows' else (
            r'(?:\(Internal\))?' if platform in ('edu_uwp','edu_win32') else '')
        number = re.fullmatch(r'(?:a(?=0\.))?(\d+)\.(\d+)(?:\.\d+)*(?:-[ab]\d+)?(?: \[(?:MCARC )?(?:trial|education|rtx)[^\]]*\])?'+suffix, raw, re.I)
        if number:
            return str(int(number[1])) + '.' + str(int(number[2]))
    raise ValueError('Unresolved ' + platform + ' storage identity: ' + repr(raw))
