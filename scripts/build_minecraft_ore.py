import sys,argparse,json
from pathlib import Path
from dataclasses import asdict
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from minecraft.ore.build import build_ore
p=argparse.ArgumentParser();p.add_argument('--docs',default='build/docs');p.add_argument('--output',required=True);p.add_argument('--baseline',required=True);p.add_argument('--evidence',required=True);p.add_argument('--only',action='append',default=[]);a=p.parse_args();r=build_ore(Path(a.docs),Path(a.output),Path(a.baseline),Path(a.evidence),a.only,source_root=Path(__file__).resolve().parents[1]);print(json.dumps(asdict(r),ensure_ascii=False));raise SystemExit(0 if r.success else 1)
