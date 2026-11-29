"""Compile explicit delivery choices from a versioned, reviewed policy."""
from pathlib import Path
from urllib.parse import urlsplit
import json
from copy import deepcopy
from .compile import url_status


def load_policy():
    policy=json.loads((Path(__file__).resolve().parents[2]/'catalog/policies.json').read_text())
    if policy.get('schema_version')!=1:
        raise ValueError('Unsupported catalog policy')
    return policy


def compile_options(url,policy):
    rule=policy.get('github_delivery') or {}
    if url_status(url)!='eligible' or urlsplit(url).hostname not in rule.get('hosts',[]):
        return []
    prefix=rule.get('mirror_prefix')
    if url_status(prefix)!='eligible':
        raise ValueError('Invalid GitHub delivery policy')
    return [{'label':rule['origin_label'],'url':url},
            {'label':rule['mirror_label'],'url':prefix+url}]


def attach_options(document,policy,*,in_place=False):
    result=document if in_place else deepcopy(document)
    for version in result['versions']:
        for offer in version.get('offers') or []:
            if 'delivery_options' not in offer:
                offer['delivery_options']=compile_options(offer.get('catalog_target') or offer.get('url'),policy)
    return result
