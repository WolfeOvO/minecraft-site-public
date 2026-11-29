"""Public metadata route identities, shared by collection and presentation."""
import re
from urllib.parse import urlsplit

DIRECT_HOSTS = frozenset({
    'dl.mcpelife.com', 'piston-data.mojang.com', 'launcher.mojang.com',
    'bmclapi2.bangbang93.com', 'download.fastmirror.net',
    'assets1.xboxlive.cn', 'assets1.xboxlive.com', 'assets2.xboxlive.com',
    'mcarc.projectxero.top',
    'download.floatingtrees.stary.pc.pl', 'vault.omniarchive.uk',
    'pub-972799f299f348e882a2d0171f4478a9.r2.dev',
    'raw.githubusercontent.com',
})
HTTP_HEAD_HOSTS = frozenset({'assets1.xboxlive.cn', 'assets1.xboxlive.com', 'assets2.xboxlive.com'})


def mobile_id(url):
    parsed = urlsplit(url)
    if parsed.hostname == 'yun.139.com':
        return parsed.fragment.split('/w/i/', 1)[1].split('?', 1)[0]
    return parsed.path.rsplit('/', 1)[1]


def provider(url):
    try:
        p = urlsplit(url)
        if (p.scheme == 'http' and p.hostname in HTTP_HEAD_HOSTS
                and not p.username and not p.password and p.port in (None, 80)):
            return 'headers'
        if p.scheme != 'https' or p.username or p.password or p.port not in (None, 443):
            return ''
    except ValueError:
        return ''
    host = (p.hostname or '').lower()
    if host == 'yun.139.com' and p.path == '/shareweb/' and re.fullmatch(r'/w/i/[A-Za-z0-9]+(?:\?pwd=[A-Za-z0-9]+)?', p.fragment):
        return 'mobile'
    if host == 'ruanhor.dpdns.org' and re.fullmatch(r'/a/g/download-netdist-files/[A-Za-z0-9]+', p.path) and not p.query and not p.fragment:
        return 'mobile'
    if host == 'bbk.endyun.ltd' and p.path.startswith('/s/'):
        return 'bbk'
    if host == 'pan.quark.cn' and p.path.startswith('/s/'):
        return 'quark'
    if host == 'drive.uc.cn' and p.path.startswith('/s/'):
        return 'uc'
    if host == 'cloud.nyan.run' and re.fullmatch(r'/s/[A-Za-z0-9]+', p.path):
        return 'cloudreve'
    if host == 'www.guangyapan.com' and re.fullmatch(r'/s/[A-Za-z0-9_-]+', p.path) and not p.fragment:
        return 'guangya'
    if host in ('www.123pan.com', '123pan.com', 'www.123pan.cn', 'www.123912.com', 'www.123865.com', 'www.123684.com') and p.path.startswith('/s/'):
        return '123'
    if any(host.endswith('.share.' + domain) for domain in ('123pan.cn', '123865.com')) and p.path.startswith('/123pan/'):
        return '123'
    if host.endswith('.sharepoint.com') or host.endswith('.sharepoint.cn') or host in ('onedrive.live.com', '1drv.ms'):
        return 'onedrive'
    if host in DIRECT_HOSTS:
        return 'headers'
    if host == 'archive.org' and p.path.startswith('/download/'):
        return 'archive'
    return ''
