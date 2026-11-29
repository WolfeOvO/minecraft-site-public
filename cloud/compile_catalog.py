"""Compile the sole download authority from source JSON and reviewed history.

No prior static publication is accepted as a runtime input. The migration-only
extractor lives in migrate_catalog.py; ordinary full/hot/offline all call here.
"""
from pathlib import Path
import argparse
import json
import os
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from minecraft.catalog.history import load_history,load_compatibility,load_editorial
from minecraft.catalog.pipeline import compile_snapshot


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from cloud.execution import require_build_host
    require_build_host(ROOT)
    registry=json.loads((ROOT/'catalog/source-registry.json').read_text())
    result=compile_snapshot(args.data,args.output,registry['platform_sources'],
        history=load_history(ROOT/'catalog'),compatibility=load_compatibility(ROOT/'catalog'),
        editorial=load_editorial(ROOT/'catalog'))
    (args.output.parent/'catalog-compile.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print('CANONICAL_CATALOG_SEALED',result['revision'],flush=True)


if __name__=='__main__':main()
