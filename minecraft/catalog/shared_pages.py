"""Current-page streaming consumers of sealed shared trees.

Large collections are restartable lazy views. Only one bounded source record and
its rendered block are detached; output is an atomic, byte-budgeted page stream.
"""
from collections import Counter

from .page_stream import write_chunks


def _core_chunks(core):
    from ..server import CHANNEL_ORDER, CHANNEL_LABEL, channel_of, version_block
    versions = core.get('versions') or ()
    counts = Counter(channel_of(row) for row in versions)
    ordered = [channel for channel in CHANNEL_ORDER if counts[channel]]
    multiple = len(ordered) > 1
    counts_text = ' · '.join(f'{CHANNEL_LABEL[c]} {counts[c]}' for c in ordered)
    hint = ('    - 标签页按渠道分组：**正式版**为正式发布，**测试版**为 beta/preview，'
            '**快照 / 预发布**为周更快照与 pre、rc 构建。\n' if multiple else '')
    game = '基岩版' if core.get('game') == 'bedrock' else 'Java 版'
    homepage = core.get('homepage') or ''
    home = f'官网：<{homepage}>' if homepage else ''
    from ..config import BASE
    yield (f'# {core["name"]}\n\n[← 服务端核心总览]({BASE}/server/)\n\n'
           f'{core.get("desc") or ""} {home}\n\n!!! note "关于这一页"\n\n'
           f'    - 收录 **{len(versions)}** 条版本（{counts_text}）、**{core.get("offer_count") or 0}** 个下载文件，按版本号倒序。\n'
           f'{hint}    - 文件类型：{game}服务端核心 / 加载器，下载后按各核心官方文档部署。\n\n'
           '## 版本列表\n\n')
    axis = core.get('axis') or 'version'
    if not versions:
        yield '_暂无数据_\n'
        return
    if not multiple:
        for ordinal, entry in enumerate(versions):
            if ordinal:yield '\n\n'
            yield version_block(entry, open_=ordinal == 0, axis=axis)
        yield '\n'
        return
    for group_no, channel in enumerate(ordered):
        if group_no:yield '\n'
        yield f'=== "{CHANNEL_LABEL[channel]} · {counts[channel]}"\n\n'
        emitted = 0
        for entry in versions:
            if channel_of(entry) != channel:continue
            if emitted:yield '\n\n'
            block = version_block(entry, open_=group_no == 0 and emitted == 0, axis=axis)
            yield '\n'.join('    '+line if line.strip() else '' for line in block.splitlines())
            emitted += 1
        yield '\n'
    yield '\n'


def emit_server(store, *, docs):
    """One server page at a time; never detach a core or its versions array."""
    if 'server.json' not in store.manifest.get('payloads', {}):return
    from ..server import HIDDEN_CORES, server_index
    document = store.payload_view('server.json')
    source = document.get('cores') or {}
    cores = {};size = 2
    for key in source:
        if key in HIDDEN_CORES:continue
        size += len(key.encode('utf-8')) + 64
        if size > 2*1024**2:raise ValueError('Server core index exceeds byte budget')
        cores[key] = source[key]
    if not cores:return
    yield write_chunks(docs, 'server/index.md', (server_index({'cores': cores}),))
    for key, core in cores.items():
        yield write_chunks(docs, f'server/{key}/index.md', _core_chunks(core))
