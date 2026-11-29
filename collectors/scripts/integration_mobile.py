"""Production mobile repair seam. Cache-only by default, complete snapshots only."""
from pathlib import Path
import json
from collect_mobile import collect, atomic_json
from source_repair_mobile import apply


def apply_mobile_candidate(docs, cache, snapshot_path=None):
    path=Path(snapshot_path) if snapshot_path else Path(cache)/'mobile/source-repair.snapshot.json'
    previous=json.loads(path.read_text()) if path.exists() else {}
    snapshot=collect(cache,previous=previous,refresh=False)
    updated,report=apply(docs,snapshot)
    atomic_json(path,snapshot)
    return updated,report
