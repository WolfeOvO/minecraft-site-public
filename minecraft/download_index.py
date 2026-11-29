"""Generate the MC download landing page from the catalog summary."""
from .config import DEVICES, GAMES, PLATFORM_PATH
from .md import table


def download_index_page(catalog):
    devices = catalog.get('devices') or {}
    rows = []
    for device in GAMES['minecraft']['devices']:
        info = devices.get(device) or {}
        count = info.get('display_count', info.get('count', 0))
        rows.append([f'[{DEVICES[device]}](../{PLATFORM_PATH[device]})', count])
    return ('# Minecraft 下载索引\n\n'
            '按平台进入版本库，再选择大版本与具体版本；各来源与下载文件保持独立。\n\n'
            + table(['平台', '版本数'], rows, ['---', '---:']) + '\n')
