"""Pinned Wiki corrections for stale private-fix template control markers.

Only raw control-marker sections are repaired. Freshly parsed prose wins; no
TTL or unrelated cache metadata is changed by replaying this public evidence.
"""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import json,re

PATH=Path(__file__).resolve().parents[1]/'catalog/wiki-private-fixes.json'
MARKERS={'priv','private'}
LABEL='未公开漏洞'


@lru_cache(maxsize=1)
def corrections():
    document=json.loads(PATH.read_text(encoding='utf-8'))
    if document.get('schema')!=1:raise ValueError('Unknown Wiki correction schema')
    return document['pages']


def repair_document(document):
    blocks=document.get('blocks') or []
    markers=[i for i,b in enumerate(blocks)if b.get('kind')=='bold' and b.get('text')in MARKERS]
    if not markers:return document
    title=document.get('title','')
    row=corrections().get(title)
    if not row or len(markers)!=len(row['private_sections']):
        raise ValueError('No exact private-section evidence: '+title)
    result=[];i=0;section=0
    while i<len(blocks):
        block=blocks[i]
        if i not in markers:
            result.append(deepcopy(block));i+=1;continue
        end=i+1
        while end<len(blocks) and blocks[end].get('kind')=='li':end+=1
        replacement=row['private_sections'][section]
        if (not replacement or replacement[0]!={'kind':'bold','text':LABEL}
                or any(b.get('kind')!='li' or not b.get('text') for b in replacement[1:])):
            raise ValueError('Invalid private-section evidence: '+title)
        issue_ids=lambda items:{m[0] for b in items for m in re.finditer(r'\b[A-Z][A-Z0-9]+-\d+\b',b.get('text',''))}
        if issue_ids(blocks[i+1:end])-issue_ids(replacement):
            raise ValueError('Correction would remove existing issue identity: '+title)
        result.extend(deepcopy(replacement));section+=1;i=end
    fixed={**document,'blocks':result,'private_fixes_evidence':{
        'revid':row['revid'],'wikitext_sha256':row['sha256'],'url':row['url']}}
    return fixed


def repair_cache(cache):
    """Validate all entries before callers write or seal any of them."""
    return {title:repair_document({**doc,'title':doc.get('title') or title})
            for title,doc in cache.items()}
