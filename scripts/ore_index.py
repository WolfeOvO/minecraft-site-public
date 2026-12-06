#!/usr/bin/env python3
"""Small title/location index for the shared Minecraft Ore UI search."""
import html
import json
import re
import sys
from pathlib import Path

TITLE = re.compile(r'<title[^>]*>(.*?)</title>', re.I | re.S)

def build_index(site: Path, game: str = "minecraft") -> list[dict[str, str]]:
    result = []
    for page in sorted(site.rglob('*.html')):
        rel = page.relative_to(site).as_posix()
        if rel.startswith('new/'):
            continue
        text = page.read_text(encoding='utf-8', errors='replace')
        if f'data-game="{game}"' not in text:
            continue
        match = TITLE.search(text)
        if not match:
            continue
        title = html.unescape(re.sub('<[^>]+>', '', match.group(1)))
        title = re.sub(r'\s+-\s+游戏版本库\s*$', '', title).strip()
        location = rel[:-len('index.html')] if rel.endswith('index.html') else rel
        result.append({'title': title, 'location': location})
    return result

def write_index(site: Path) -> int:
    entries = build_index(site)
    target = site/'search'/'ore-index.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(entries, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    stardew = build_index(site, game='stardew')
    (target.parent/'stardew-index.json').write_text(
        json.dumps(stardew, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return len(entries)

if __name__=='__main__':
    site = Path(sys.argv[1] if len(sys.argv)>1 else 'site')
    print(f'[ore-index] {write_index(site)} Minecraft pages')
