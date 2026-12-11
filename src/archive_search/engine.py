from __future__ import annotations
import sqlite3
from pathlib import Path
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
from difflib import get_close_matches
from importlib.resources import files
import os
import threading
from contextlib import contextmanager
from .parsers import extract, SUPPORTED
from .query import parse

SKIP = {'.git','.hg','.svn','node_modules','__pycache__','.venv','venv','.pytest_cache','dist','build'}

@dataclass
class ScanReport:
    indexed: int = 0
    unchanged: int = 0
    removed: int = 0
    errors: list[str] = field(default_factory=list)

@dataclass(frozen=True)
class Result:
    path: str
    name: str
    extension: str
    snippet: str
    score: float

class Engine:
    def __init__(self, database: str | Path):
        self.database = Path(database).expanduser().resolve()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._scan_lock = threading.Lock()
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript(files('archive_search').joinpath('schema.sql').read_text())

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def roots(self):
        with self.connect() as db:
            return [Path(r[0]) for r in db.execute('SELECT path FROM roots ORDER BY path')]

    def add_root(self, root):
        root = Path(root).expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f'Not a directory: {root}')
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO roots VALUES (?)', (str(root),))
        return root

    def scan(self, root=None, workers=4, stop=None, progress=None):
        with self._scan_lock:
            if root is not None:
                self.add_root(root)
            report = ScanReport()
            roots = self.roots()
            seen, pending, complete = set(), [], True
            with self.connect() as db:
                known = {r['path']: (r['mtime_ns'],r['size']) for r in db.execute('SELECT path,mtime_ns,size FROM documents')}
                def walk_error(exc):
                    nonlocal complete
                    complete = False
                    report.errors.append(str(exc))
                for root in roots:
                    if not root.is_dir():
                        walk_error(f'Unavailable root: {root}')
                        continue
                    for directory, dirs, names in os.walk(root, onerror=walk_error):
                        if stop and stop.is_set():
                            return report
                        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith('.') and not (Path(directory)/d).is_symlink()]
                        for name in names:
                            p = Path(directory)/name
                            if name.startswith('.') or p.suffix.lower() not in SUPPORTED or p.is_symlink():
                                continue
                            key = str(p)
                            if key in seen:
                                continue
                            seen.add(key)
                            try:
                                st = p.stat()
                                if known.get(key) == (st.st_mtime_ns,st.st_size):
                                    report.unchanged += 1
                                else:
                                    pending.append((p,st.st_mtime_ns,st.st_size))
                            except OSError as exc:
                                walk_error(exc)
                def load(item):
                    p, mtime, size = item
                    try:
                        body, digest = extract(p)
                        st = p.stat()
                        if (st.st_mtime_ns,st.st_size) != (mtime,size):
                            raise ValueError('file changed while reading; retry next scan')
                        return (str(p),p.name,p.suffix.lower(),mtime,size,digest,body), None
                    except Exception as exc:
                        return None, f'{p}: {exc}'
                with ThreadPoolExecutor(max_workers=max(1,min(16,workers))) as pool:
                    # Bounded batches prevent holding the contents of thousands of files in memory.
                    for start in range(0,len(pending),32):
                        if stop and stop.is_set():
                            return report
                        for row, error in pool.map(load,pending[start:start+32]):
                            if error:
                                report.errors.append(error)
                            else:
                                db.execute('''INSERT INTO documents(path,name,extension,mtime_ns,size,sha256,body) VALUES(?,?,?,?,?,?,?)
                                ON CONFLICT(path) DO UPDATE SET name=excluded.name,extension=excluded.extension,mtime_ns=excluded.mtime_ns,size=excluded.size,sha256=excluded.sha256,body=excluded.body''',row)
                                report.indexed += 1
                        db.commit()
                        if progress:
                            progress(min(start+32,len(pending)),len(pending))
                if complete:
                    stale = set(known)-seen
                    db.executemany('DELETE FROM documents WHERE path=?', ((p,) for p in stale))
                    report.removed = len(stale)
            return report

    def remove_root(self, root):
        with self._scan_lock, self.connect() as db:
            db.execute('DELETE FROM roots WHERE path=?',(str(Path(root).expanduser().resolve()),))
            roots = [Path(r[0]) for r in db.execute('SELECT path FROM roots')]
            stale = [r[0] for r in db.execute('SELECT path FROM documents') if not any(Path(r[0]).is_relative_to(p) for p in roots)]
            db.executemany('DELETE FROM documents WHERE path=?',((p,) for p in stale))

    def _filters(self,q):
        clauses, args = [], []
        if q.extensions:
            clauses.append('d.extension IN ('+','.join('?' for _ in q.extensions)+')')
            args.extend(q.extensions)
        for path in q.paths:
            clauses.append('instr(lower(d.path),lower(?)) > 0')
            args.append(path)
        return clauses,args

    def search(self, raw, limit=100, fuzzy=True):
        q = parse(raw)
        limit = max(1,min(int(limit),500))
        clauses,args = self._filters(q)
        def run(db, match):
            if match:
                where = ' AND '.join(['search_index MATCH ?']+clauses)
                sql = f'''SELECT d.path,d.name,d.extension,snippet(search_index,1,'[',']',' … ',24) AS snippet,-bm25(search_index,4.0,1.0) AS score
                    FROM search_index JOIN documents d ON d.id=search_index.rowid WHERE {where} ORDER BY score DESC,d.path LIMIT ?'''
                values = [match,*args,limit]
            else:
                where = ' WHERE '+' AND '.join(clauses) if clauses else ''
                sql = f'SELECT d.path,d.name,d.extension,substr(d.body,1,240) AS snippet,0.0 AS score FROM documents d{where} ORDER BY d.mtime_ns DESC,d.path LIMIT ?'
                values = [*args,limit]
            return [Result(**dict(r)) for r in db.execute(sql,values)]
        with self.connect() as db:
            results = run(db,q.match)
            if not results and fuzzy and len(q.words)==1 and q.words[0].isalnum() and '"' not in raw and '*' not in raw:
                word = q.words[0].lower()
                vocab = [r[0] for r in db.execute('SELECT term FROM vocabulary WHERE length(term) BETWEEN ? AND ? ORDER BY doc DESC LIMIT 50000',(max(1,len(word)-2),len(word)+2))]
                alternatives = get_close_matches(word,vocab,n=4,cutoff=.72)
                if alternatives:
                    results = run(db,' OR '.join('"'+w.replace('"','""')+'"' for w in alternatives))
            return results

    def semantic(self, raw, limit=100):
        """Optional latent semantic ranking, capped for desktop memory usage."""
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.decomposition import TruncatedSVD
        from sklearn.preprocessing import normalize
        import numpy as np
        q = parse(raw)
        if not q.words:
            return self.search(raw,limit)
        clauses,args = self._filters(q)
        where = ' WHERE '+' AND '.join(clauses) if clauses else ''
        with self.connect() as db:
            rows = db.execute('SELECT d.path,d.name,d.extension,substr(d.body,1,20000) body FROM documents d'+where+' ORDER BY d.mtime_ns DESC LIMIT 2000',args).fetchall()
        if not rows:
            return []
        vectorizer = TfidfVectorizer(max_features=15000,ngram_range=(1,2),sublinear_tf=True)
        try:
            matrix = vectorizer.fit_transform([r['name']+' '+r['body'] for r in rows])
        except ValueError:
            return []
        query = vectorizer.transform([' '.join(q.words)])
        if not query.nnz:
            return []
        n = min(64,matrix.shape[0]-1,matrix.shape[1]-1)
        if n>=2:
            svd = TruncatedSVD(n_components=n,random_state=42)
            doc_vectors = normalize(svd.fit_transform(matrix))
            query_vector = normalize(svd.transform(query))
            scores = (doc_vectors @ query_vector.T).ravel()
        else:
            scores = (matrix @ query.T).toarray().ravel()
        return [Result(rows[i]['path'],rows[i]['name'],rows[i]['extension'],rows[i]['body'][:240],float(scores[i])) for i in np.argsort(-scores)[:max(1,min(int(limit),500))] if scores[i]>0.01]

    def duplicates(self):
        with self.connect() as db:
            rows = db.execute('SELECT sha256,path,size FROM documents WHERE sha256 IN (SELECT sha256 FROM documents GROUP BY sha256 HAVING count(*)>1) ORDER BY sha256,path')
            groups = {}
            for r in rows:
                groups.setdefault(r['sha256'],[]).append((r['path'],r['size']))
            return list(groups.values())

    def stats(self):
        with self.connect() as db:
            row = db.execute('SELECT count(*),coalesce(sum(size),0) FROM documents').fetchone()
            return {'documents':row[0],'bytes':row[1],'roots':len(self.roots())}

    def preview(self,path):
        with self.connect() as db:
            r = db.execute('SELECT body FROM documents WHERE path=?',(path,)).fetchone()
            return r[0] if r else ''
