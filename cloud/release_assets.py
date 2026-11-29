"""Exact release identity lookup includes drafts without public-tag assumptions."""
import json,subprocess


def output(*args):
    return subprocess.check_output(args,text=True,timeout=30).strip()


def release_by_tag(repo,tag):
    pages=json.loads(output('gh','api','--paginate','--slurp',
                            'repos/'+repo+'/releases?per_page=100'))
    matches=[row for page in pages for row in page if row.get('tag_name')==tag]
    if len(matches)!=1:raise ValueError('One exact release is required: '+tag)
    return matches[0]
