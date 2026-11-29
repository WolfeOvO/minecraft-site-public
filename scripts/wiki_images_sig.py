#!/usr/bin/env python3
"""Stable fingerprint of visible version-image metadata, not fetch timestamps."""
import hashlib,json,sys
from pathlib import Path


def fingerprint(doc):
    result={}
    for title,page in doc.get('pages',{}).items():
        result[title]={k:page.get(k) for k in ['title','wiki_url','status']}
        result[title]['images']=[{k:im.get(k) for k in ['file_title','url','descriptionurl','width','height','label','group','field','rights']} for im in page.get('images',[])]
    return hashlib.sha256(json.dumps(result,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

if __name__=='__main__':
    try:doc=json.loads(Path(sys.argv[1]).read_text())
    except (OSError,ValueError):doc={}
    print(fingerprint(doc))
