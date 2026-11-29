"""Observe MC catalog sources into review candidates, never publish them."""
from pathlib import Path
import sys,json,re,argparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from minecraft.mc_catalog_sources import fetch,parse_mcnav,parse_mcjpg,parse_json_navigation,current_links,observe,write_json
from minecraft.mc_catalog import CONTENT_ROOT


def refresh(root: Path, sources: Path) -> dict:
    result={'success':True,'sources':[],'errors':[],'automatic_replacement':False}
    for source in json.loads(sources.read_text())['sources']:
        sid=source['id'];urls=source['upstream_urls']
        try:
            known=current_links(CONTENT_ROOT,source['pages']);metadata={'fetches':[]}
            def get(url):
                text,info=fetch(url);metadata['fetches'].append(info)
                p=root/'raw'/sid/(info['sha256']+'.txt');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
                return text
            if sid=='mcnav':records=parse_mcnav(get(urls[0]))
            else:
                repo='MineJPGcraft/MCJPG' if sid=='mcjpg' else 'teaSummer/MCiSEE'
                commit=json.loads(get('https://api.github.com/repos/'+repo+'/commits/main'))['sha']
                if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('Invalid source commit')
                metadata['commit']=commit;records=[]
                for url in [u for u in urls if u.startswith('https://raw.githubusercontent.com/')]:
                    text=get(url.replace('/main/','/'+commit+'/'))
                    records.extend(parse_mcjpg(text) if sid=='mcjpg' else parse_json_navigation(json.loads(text),base_url='https://mcisee.top/'))
            minimum={'mcnav':150,'mcjpg':55,'mcisee':120}[sid]
            if len(records)<minimum:raise ValueError('Implausibly small source result')
            result['sources'].append(observe(root,sid,urls[0],records,known,metadata))
        except Exception as exc:
            result['success']=False;result['errors'].append({'source':sid,'error':str(exc)})
    write_json(root/'latest.json',result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,default=Path('/data/mc-catalog-upstream'));p.add_argument('--sources',type=Path,default=Path(__file__).resolve().parents[1]/'content/minecraft/sources.json');a=p.parse_args()
    r=refresh(a.state,a.sources);print(json.dumps(r,ensure_ascii=False));raise SystemExit(0 if r['success'] else 1)
