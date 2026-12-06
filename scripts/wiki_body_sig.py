"""Content-only Wiki fingerprint for incremental publishing, no network."""
import hashlib
import json
import sys
from pathlib import Path


def fingerprint(path):
    try:
        data=json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):
        data={}
    content={key:{"intro":value.get("intro") or '',"blocks":value.get("blocks") or []}
             for key,value in data.items() if isinstance(value,dict)}
    return hashlib.sha256(json.dumps(content,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


if __name__=='__main__':
    print(fingerprint(sys.argv[1]))
