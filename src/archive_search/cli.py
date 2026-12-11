import argparse
import json
import os
from pathlib import Path
from dataclasses import asdict
from .engine import Engine


def default_database():
    base = Path(os.environ.get('LOCALAPPDATA', Path.home()/'.local'/'share'))
    if os.sys.platform == 'darwin':
        base = Path.home()/'Library'/'Application Support'
    return base/'Archive'/'index.sqlite3'


def main(argv=None):
    p = argparse.ArgumentParser(prog='archive-search',description='Private local document search')
    p.add_argument('--db',type=Path,default=default_database())
    sub = p.add_subparsers(dest='command')
    sub.add_parser('gui')
    scan = sub.add_parser('index'); scan.add_argument('folder',nargs='?',type=Path)
    scan.add_argument('--workers',type=int,default=4)
    search = sub.add_parser('search'); search.add_argument('query'); search.add_argument('--limit',type=int,default=20); search.add_argument('--semantic',action='store_true'); search.add_argument('--exact',action='store_true'); search.add_argument('--json',action='store_true')
    sub.add_parser('stats'); sub.add_parser('duplicates'); sub.add_parser('roots')
    remove = sub.add_parser('remove'); remove.add_argument('folder',type=Path)
    a = p.parse_args(argv)
    try:
        engine = Engine(a.db)
        if a.command in (None,'gui'):
            try:
                from .gui import launch
            except ImportError as exc:
                raise ImportError('Qt desktop dependencies missing; install with pip install -e ".[gui]"') from exc
            launch(engine)
        elif a.command=='index':
            print(json.dumps(asdict(engine.scan(a.folder,workers=a.workers)),indent=2))
        elif a.command=='search':
            results = engine.semantic(a.query,a.limit) if a.semantic else engine.search(a.query,a.limit,not a.exact)
            if a.json:
                print(json.dumps([asdict(r) for r in results],indent=2,ensure_ascii=False))
            else:
                for r in results:
                    print(f'{r.path}\n  {r.snippet.replace(chr(10)," ")}\n')
        elif a.command=='stats': print(json.dumps(engine.stats(),indent=2))
        elif a.command=='duplicates': print(json.dumps(engine.duplicates(),indent=2))
        elif a.command=='roots': print('\n'.join(map(str,engine.roots())))
        elif a.command=='remove': engine.remove_root(a.folder)
    except (ValueError, OSError, ImportError) as exc:
        p.exit(1,f'Archive: {exc}\n')

if __name__=='__main__': main()
