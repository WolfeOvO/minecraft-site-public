#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build data/wiki_channels.json from Minecraft Wiki version-history wikitext.

Refresh procedure (minecraft.wiki blocks plain requests with an Anubis challenge,
so the pages must be fetched by a real browser, e.g. CDP):

    # in a browser tab on minecraft.wiki (after the challenge passes):
    fetch('/api.php?action=parse&page=Bedrock_Edition_version_history&prop=wikitext&format=json&formatversion=2')
    fetch('/api.php?action=parse&page=Bedrock_Edition_version_history/Development_versions&prop=wikitext&format=json&formatversion=2')

Save the two wikitext blobs, then:

    python3 scripts/wiki_channels.py /tmp/wiki_bedrock.txt /tmp/wiki_bedrock_dev.txt

Output: data/wiki_channels.json  {"bedrock": {"release": [...], "test": {ver: preview|beta}}}
sync.py uses it as the authoritative release/test classification (upstream label kept
in meta.upstream_channel).
"""
import json
import re
import sys
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")


def norm(v):
    parts = str(v).strip().split(".")
    if len(parts) >= 2 and parts[0] == "1" and parts[1].isdigit() and int(parts[1]) >= 22:
        return ".".join(parts[1:])
    return str(v).strip()


def main():
    main_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/wiki_bedrock.txt"
    dev_path = sys.argv[2] if len(sys.argv) > 2 else "/tmp/wiki_bedrock_dev.txt"
    main_wt = Path(main_path).read_text(encoding="utf-8")
    dev_wt = Path(dev_path).read_text(encoding="utf-8")

    test = {}
    for line in dev_wt.splitlines():
        m = re.match(r"\*\s*\[\[Bedrock Edition (Preview|Beta) ", line)
        if not m:
            continue
        kind = "preview" if m.group(1) == "Preview" else "beta"
        for ver in re.findall(r"\b\d+\.\d+(?:\.\d+)*\b", line):
            test.setdefault(norm(ver), kind)
        for base_ver, alt in re.findall(r"(\d+\.\d+\.\d+)/(\d+)", line):
            head = base_ver.rsplit(".", 1)[0]
            test.setdefault(norm(f"{head}.{alt}"), kind)

    releases = sorted({norm(v) for v in re.findall(r"\[\[Bedrock Edition ([\d.]+)\|", main_wt)})
    out = {"bedrock": {"release": releases, "test": test}}
    (DATA / "wiki_channels.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"wiki: {len(releases)} releases, {len(test)} test builds -> data/wiki_channels.json")


if __name__ == "__main__":
    main()
