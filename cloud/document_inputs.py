"""Stage authored documents/assets; generated Markdown is build-only output."""
from pathlib import Path
import shutil

GENERATED_PREFIXES=('download/','resources/','server/','runtime/java/',
                    'minecraft/launchers/','minecraft/guide/','minecraft/versions/',
                    'minecraft/java/','minecraft/android/','minecraft/ios/',
                    'minecraft/windows/','minecraft/edu-uwp/','minecraft/edu-win32/',
                    'stardew/','terraria/','rustedwarfare/')
GENERATED_FILES=frozenset(('index.md','about.md','preread.md','minecraft/index.md'))


def is_generated_document(rel):
    return rel.endswith('.md') and (rel in GENERATED_FILES or rel.startswith(GENERATED_PREFIXES))


def prepare_documents(root,destination):
    root=Path(root).resolve();destination=Path(destination).resolve()
    if not destination.is_relative_to(root/'build'):
        raise ValueError('Generated documents must stay in the build directory')
    destination.mkdir(parents=True,exist_ok=False)
    for source in sorted((root/'docs').rglob('*')):
        if not source.is_file():continue
        rel=source.relative_to(root/'docs').as_posix()
        if is_generated_document(rel):continue
        if source.is_symlink():raise ValueError('Document input must not be a symlink')
        target=destination/rel;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,target)
    return destination
