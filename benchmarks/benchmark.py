import argparse
from pathlib import Path
import random
import statistics
import tempfile
import time
from archive_search.engine import Engine

p=argparse.ArgumentParser(); p.add_argument('--files',type=int,default=1000); a=p.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp); root=base/'docs'; root.mkdir(); rng=random.Random(42)
    terms=['matrix','eigenvector','astronomy','python','queue','geometry','music','algorithm','calculus','database']
    for i in range(a.files): (root/f'doc{i:06}.txt').write_text(' '.join(rng.choices(terms,k=200)))
    engine=Engine(base/'index.sqlite3'); t=time.perf_counter(); report=engine.scan(root); elapsed=time.perf_counter()-t
    print(f'Indexed {report.indexed} files in {elapsed:.3f}s; errors: {len(report.errors)}')
    timings=[]
    for i in range(30):
        t=time.perf_counter(); engine.search(rng.choice(terms),limit=20); timings.append((time.perf_counter()-t)*1000)
    print(f'Median keyword search: {statistics.median(timings):.2f} ms (synthetic corpus)')
