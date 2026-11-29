#!/usr/bin/env python3
"""Apply wolfeovo deployment patches to a Spectrollay/minecraft_repository build.

Usage: spectrollay-patch.py <build-dir> <version-tag>

Patches make the static site work under a sub-directory (e.g. /spectrollay/):
  * rootPath-based data dir instead of domain-root /data
  * local status.xml path (site not in maintenance)
  * local reciprocal links / donors paths
  * cache-busting ?v=<version-tag> on patched JS references

Exits non-zero when an expected upstream pattern is missing, so the caller can
keep the previous good build instead of deploying a broken one.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(sys.argv[1])
# A local patch revision must change the URL even without an upstream commit.
PATCH_REVISION = "nested-mc-v3-access"
BASE_VER = sys.argv[2] if len(sys.argv) > 2 else "dev"
VER = BASE_VER if BASE_VER.endswith('-' + PATCH_REVISION) else BASE_VER + '-' + PATCH_REVISION
PROJECT_URL = "https://github.com/Minecraft-Kit/mclang_cn"
errors = []
patched = []


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


def write(p, s):
    (ROOT / p).write_text(s, encoding="utf-8")


def sub_block(path, pattern, replacement, label, expect):
    """Regex-replace one block; skip when already at the target state."""
    s = read(path)
    if expect in s:
        return
    new, n = re.subn(pattern, replacement, s, count=1, flags=re.S)
    if n != 1:
        errors.append(f"{path}: pattern missing ({label})")
        return
    write(path, new)
    patched.append(f"{path}:{label}")


# --- JS data paths -----------------------------------------------------------
for f in ["javascript/public_define.js", "javascript/data_driven.js",
          "javascript/download_index_main.js", "javascript/download_index_version.js"]:
    p = ROOT / f
    if not p.is_file():
        errors.append(f"{f}: file missing")
        continue
    s = read(f)
    if "data = rootPath + '/data';" not in s:
        s2, n = re.subn(r"(let\s+)?data\s*=\s*hostPath\s*\+\s*'/data';",
                        lambda m: (m.group(1) or "") + "data = rootPath + '/data';", s, count=1)
        if n != 1:
            errors.append(f"{f}: data base assignment not found")
        else:
            write(f, s2)
            patched.append(f"{f}:data-base")

# status.xml: https branch pointed at <domain>/data + rootPath + /status.xml
sub_block("javascript/public_define.js",
          r"if\s*\(\s*hostPath\.includes\('https'\)\s*\)\s*\{\s*status\s*=\s*data\s*\+\s*rootPath\s*\+\s*'/status\.xml';\s*\}\s*else\s*\{\s*status\s*=\s*rootPath\s*\+\s*'/data/status\.xml';\s*\}",
          "status = data + '/minecraft_repository/status.xml';",
          "status-path",
          "status = data + '/minecraft_repository/status.xml';")

for f in ["javascript/download_index_main.js", "javascript/download_index_version.js"]:
    sub_block(f,
              r"if\s*\(\s*hostPath\.includes\('https'\)\s*\)\s*\{\s*dataPath\s*=\s*data\s*\+\s*'/minecraft_repository';\s*\}\s*else\s*\{\s*dataPath\s*=\s*rootPath\s*\+\s*'/data';\s*\}",
              "dataPath = data + '/minecraft_repository';",
              "dataPath",
              "dataPath = data + '/minecraft_repository';")

sub_block("javascript/data_driven.js",
          r"if\s*\(\s*hostPath\.includes\('https'\)\s*\)\s*\{\s*reciprocal_links\s*=\s*data\s*\+\s*'/minecraft_repository'\s*\+\s*'/reciprocal_links\.json';\s*\}\s*else\s*\{\s*reciprocal_links\s*=\s*rootPath\s*\+\s*'/data/reciprocal_links\.json';\s*\}",
          "reciprocal_links = data + '/minecraft_repository/reciprocal_links.json';",
          "reciprocal-links",
          "reciprocal_links = data + '/minecraft_repository/reciprocal_links.json';")

sub_block("javascript/data_driven.js",
          r"if\s*\(\s*window\.location\.origin\.includes\('https'\)\s*\)\s*\{\s*donors\s*=\s*data\s*\+\s*'/minecraft_repository'\s*\+\s*'/donors\.json';\s*\}\s*else\s*\{\s*donors\s*=\s*rootPath\s*\+\s*'/data/donors\.json';\s*\}",
          "donors = data + '/minecraft_repository/donors.json';",
          "donors",
          "donors = data + '/minecraft_repository/donors.json';")

# Optional: the test-branch jump links should stay inside this deployment
for f in ["javascript/public_script.js"]:
    p = ROOT / f
    if p.is_file():
        s = read(f)
        s2 = s.replace("hostPath + '/minecraft_repository_test'", "rootPath + '/index.html'")
        s2 = s2.replace("hostPath + '/minecraft_repository'", "rootPath + '/index.html'")
        if s2 != s:
            write(f, s2)
            patched.append(f"{f}:test-jumps")

# --- Chinese translation fix project: navigation only -----------------------
# Do not blanket-replace mclang_cn: image paths, access-control folder lists,
# historical prose and upstream data dependencies are not project navigation.
OLD_PROJECT = re.compile(
    r"https?://(?:(?:spectrollay\.(?:github\.io|com))/mclang_cn|"
    r"(?:github\.com|gitea\.com|gitee\.com)/(?:Spectrollay|Minecraft-Kit)/mclang_cn)"
    r"(?:/[^\s\"'<>`);]*)?(?:\?[^\s\"'<>`);]*)?",
    re.I,
)
NAV_ATTR = re.compile(r"\b(href|onclick|js)\s*=\s*([\"'])(.*?)\2", re.S | re.I)
CALL_URL = re.compile(r"((?:openLink|ifNavigating|copyText)\(\s*(?:[\"']open[\"']\s*,\s*)?)([\"'`])([^\"'`]+)\2")
LOCAL_PROJECT = re.compile(r"(?:\$\{rootPath\}/|(?:\.\./|\./|/spectrollay/|/)?)mclang_cn/?(?:index\.html)?(?:[?#].*)?$", re.I)
project_changes = []
for path in sorted(ROOT.rglob('*')):
    if path.suffix not in ('.html', '.js'):
        continue
    s = path.read_text(encoding='utf-8')
    original = s
    # Feed URLs retain their feed suffix; these are metadata, not clickable links.
    s = re.sub(r'https://github\.com/Spectrollay/mclang_cn/(releases|commits)\.atom',
               lambda m: PROJECT_URL + '/' + m.group(1) + '.atom', s)
    def attr_replace(m):
        value = m.group(3)
        if m.group(1).lower() == 'href' and '.atom' in value:
            return m.group(0)
        value = OLD_PROJECT.sub(PROJECT_URL, value)
        if m.group(1).lower() == 'href' and LOCAL_PROJECT.fullmatch(value):
            value = PROJECT_URL
        if value == m.group(3):
            return m.group(0)
        return m.group(1) + '=' + m.group(2) + value + m.group(2)
    s = NAV_ATTR.sub(attr_replace, s)
    def call_replace(m):
        value = m.group(3)
        if OLD_PROJECT.fullmatch(value) or LOCAL_PROJECT.fullmatch(value):
            value = PROJECT_URL
        return m.group(1) + m.group(2) + value + m.group(2)
    s = CALL_URL.sub(call_replace, s)
    if path.relative_to(ROOT).as_posix() == 'mclang_cn/index.html':
        # Legacy mirror/download buttons are also links to this project.
        for old in ('https://pan.huang1111.cn/s/E74A7Fb',
                    'https://www.cubezone.cc/resources/47/'):
            s = s.replace("openLink('" + old + "')", "openLink('" + PROJECT_URL + "')")
        s = s.replace("copyText(window.location.href, 'link')", "copyText('" + PROJECT_URL + "', 'link')")
    if s != original:
        path.write_text(s, encoding='utf-8')
        project_changes.append(str(path.relative_to(ROOT)))
        patched.append(str(path.relative_to(ROOT)) + ':project-links')

# --- Nested Minecraft deployment root --------------------------------------
DEPLOY_BASE = '/gamelib/minecraft/spectrollay'
# Inline HTML, accessibility and experiments can otherwise reset the shared root.
for path in sorted(ROOT.rglob('*')):
    if path.suffix not in ('.js', '.html'):
        continue
    text = path.read_text(encoding='utf-8')
    updated = re.sub(r"^(\s*(?:let\s+)?rootPath\s*=\s*)[^\n]+;\s*$",
                     lambda match: match.group(1) + repr(DEPLOY_BASE) + ';', text, flags=re.M)
    if updated != text:
        path.write_text(updated, encoding='utf-8')
        patched.append(str(path.relative_to(ROOT)) + ':all-nested-roots')

# The obsolete pre-2024 settings migration called a settings-only function on
# ordinary pages. Keep visitor settings rather than auto-clearing local state.
sub_block('javascript/public_script.js',
          r"if\s*\(firstVisit\s*<\s*'2024-05-25'\)\s*\{[^}]*clearStorage\(\);\s*\}",
          '// Self-hosted mirror: preserve local settings; obsolete migration disabled.',
          'disable-obsolete-storage-migration',
          '// Self-hosted mirror: preserve local settings; obsolete migration disabled.')

# This local mirror permits direct/deep visits without a daily homepage gate.
sub_block('javascript/public_script.js', r'function checkFirstVisit\(\)\s*\{',
          'function checkFirstVisit() {\n    // Self-hosted mirror: direct and daily visits are unrestricted.\n    return;',
          'disable-daily-homepage-gate',
          '// Self-hosted mirror: direct and daily visits are unrestricted.')
for path in sorted((ROOT / 'javascript').glob('*.js')):
    text = path.read_text(encoding='utf-8')
    original = text
    text = re.sub(r"^(\s*(?:let\s+)?rootPath\s*=\s*)[^\n]+;\s*$",
                  lambda m: m.group(1) + repr(DEPLOY_BASE) + ';', text, flags=re.M)
    # Only local absolute path literals; do not rewrite external upstream URLs
    # or the minecraft_repository data folder concatenated to the data base.
    def local_path(match):
        before = text[:match.start()]
        if re.search(r'\bdata\s*\+\s*$', before):
            return match.group(0)
        return match.group(1) + DEPLOY_BASE + '/'
    text = re.sub(r"(['\"])/minecraft_repository/", local_path, text)
    if text != original:
        path.write_text(text, encoding='utf-8')
        patched.append(str(path.relative_to(ROOT)) + ':nested-root')
for name in ['public_script', 'public_define', 'data_driven', 'download_index_main',
             'download_index_version', 'custom_elements', 'editions', 'advanced']:
    if "rootPath = '" + DEPLOY_BASE + "';" not in read('javascript/' + name + '.js'):
        errors.append(name + ': nested deployment root missing')

# --- HTML: local RSS feeds + cache-busting ----------------------------------
JS = ["public_define.js", "download_index_main.js", "public_script.js",
      "download_index_version.js", "data_driven.js", "custom_elements.js",
      "editions.js", "advanced.js"]
for html in ROOT.rglob("*.html"):
    s = html.read_text(encoding="utf-8")
    o = s
    for name in JS:
        s = re.sub(r"javascript/" + re.escape(name) + r"(\?v=[^\"']*)?\"",
                   f"javascript/{name}?v={VER}\"", s)
    s = s.replace("https://spectrollay.github.io/data/minecraft_repository/messages.xml",
                  "./data/minecraft_repository/messages.xml")
    s = s.replace("https://spectrollay.github.io/data/minecraft_repository/database.xml",
                  "./data/minecraft_repository/database.xml")
    s = s.replace('"/minecraft_repository/', '"' + DEPLOY_BASE + '/')
    s = s.replace("'/minecraft_repository/", "'" + DEPLOY_BASE + '/')
    # Add an unobtrusive parent link inside the native scrolling content.
    if 'class="repository-parent-link"' not in s:
        s = re.sub(r'(<main\b[^>]*id="main"[^>]*>)',
                   lambda m: m[1] + '<nav class="repository-parent-link" style="padding:12px 16px"><a href="/">← Minecraft 版本库</a></nav>',
                   s, count=1)
    if re.search(r'<main\b[^>]*id="main"[^>]*>', o) and 'class="repository-parent-link"' not in s:
        errors.append(str(html.relative_to(ROOT)) + ': Minecraft parent link missing')
    if s != o:
        html.write_text(s, encoding="utf-8")
        rel = str(html.relative_to(ROOT))
        if rel not in [x.split(":")[0] for x in patched]:
            patched.append(rel + ":html")

# --- Post-conditions on required files --------------------------------------
required = {
    "javascript/public_define.js": [
        "data = rootPath + '/data';",
        "status = data + '/minecraft_repository/status.xml';",
    ],
    "javascript/download_index_main.js": ["dataPath = data + '/minecraft_repository';"],
    "javascript/download_index_version.js": ["dataPath = data + '/minecraft_repository';"],
    "javascript/data_driven.js": [
        "reciprocal_links = data + '/minecraft_repository/reciprocal_links.json';",
        "donors = data + '/minecraft_repository/donors.json';",
    ],
}
for f, needles in required.items():
    p = ROOT / f
    if not p.is_file():
        errors.append(f"{f}: missing after patch")
        continue
    s = read(f)
    for needle in needles:
        if needle not in s:
            errors.append(f"{f}: post-check failed for {needle!r}")

# Fail closed if upstream still emits old project destinations in navigation.
for path in ROOT.rglob('*'):
    if path.suffix not in ('.html', '.js'):
        continue
    text = path.read_text(encoding='utf-8')
    for match in NAV_ATTR.finditer(text):
        if match.group(1).lower() == 'href' and '.atom' in match.group(3):
            continue
        for destination in OLD_PROJECT.finditer(match.group(3)):
            if destination.group(0) != PROJECT_URL:
                errors.append(f'{path.relative_to(ROOT)}: stale project link {destination.group(0)}')
    for match in CALL_URL.finditer(text):
        value = match.group(3)
        if (OLD_PROJECT.fullmatch(value) and value != PROJECT_URL) or LOCAL_PROJECT.fullmatch(value):
            errors.append(f'{path.relative_to(ROOT)}: stale project call {value}')
for f in ('home/bedrock_edition.html', 'javascript/public_define.js', 'mclang_cn/index.html'):
    if PROJECT_URL not in read(f):
        errors.append(f'{f}: project URL missing')

if errors:
    print("PATCH FAILED")
    for e in errors:
        print(" -", e)
    sys.exit(1)

print(f"patched {len(patched)} targets with version tag {VER}")
