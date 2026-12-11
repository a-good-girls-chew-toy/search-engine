from pathlib import Path
import pytest
from archive_search.engine import Engine
from archive_search.query import parse

@pytest.fixture
def library(tmp_path):
    root=tmp_path/'library'; root.mkdir()
    (root/'math.md').write_text('Eigenvectors and eigenvalues. Linear algebra matrix diagonalisation.')
    (root/'java.py').write_text('matrix java queue sorting and algorithms')
    (root/'notes.txt').write_text('linear algebra eigenvectors')
    e=Engine(tmp_path/'index.sqlite3'); e.scan(root)
    return e,root

def names(results):return {r.name for r in results}

def test_keyword(library):
    e,_=library; assert names(e.search('eigenvectors'))=={'math.md','notes.txt'}
def test_phrase(library):
    e,_=library; assert names(e.search('"linear algebra" ext:md'))=={'math.md'}
def test_boolean(library):
    e,_=library; assert names(e.search('matrix NOT java'))=={'math.md'}
    assert names(e.search('queue OR eigenvalues'))=={'math.md','java.py'}
def test_prefix(library):
    e,_=library; assert names(e.search('eigenv*'))=={'math.md','notes.txt'}
def test_typo(library):
    e,_=library; assert 'notes.txt' in names(e.search('eigenvectrs'))
    assert not e.search('eigenvectrs',fuzzy=False)
def test_filter_only(library):
    e,_=library; assert names(e.search('ext:txt'))=={'notes.txt'}
def test_path(library):
    e,_=library; assert names(e.search('path:"library" ext:py'))=={'java.py'}
def test_incremental(library):
    e,root=library; assert e.scan().unchanged==3
    (root/'notes.txt').write_text('new subject: astronomy and galaxies')
    (root/'java.py').unlink(); r=e.scan(); assert (r.indexed,r.removed)==(1,1)
    assert names(e.search('galaxies'))=={'notes.txt'}; assert not e.search('queue')
def test_duplicates(library):
    e,root=library; (root/'copy.md').write_bytes((root/'math.md').read_bytes()); e.scan(); assert len(e.duplicates())==1; assert len(e.duplicates()[0])==2
    assert (root/'copy.md').exists()
def test_remove(library):
    e,root=library; e.remove_root(root); assert e.stats()['documents']==0; assert (root/'math.md').exists()
def test_missing_root(library):
    e,root=library; root.rename(root.with_name('offline')); assert e.scan().errors; assert e.stats()['documents']==3
def test_excluded(library):
    e,root=library; (root/'.git').mkdir(); (root/'.git'/'secret.txt').write_text('private token'); e.scan(); assert not e.search('private')
def test_bad_query(library):
    e,_=library
    for q in ['OR matrix','matrix OR','"unclosed']:
        with pytest.raises(ValueError):e.search(q)
def test_safe_query(library):
    e,_=library; e.search("'; DROP TABLE documents; --"); assert e.stats()['documents']==3
def test_semantic(library):
    pytest.importorskip('sklearn'); e,_=library; assert e.semantic('linear algebra'); assert not e.semantic('zzzzqqqq')
def test_docx(library):
    docx=pytest.importorskip('docx'); e,root=library; d=docx.Document(); d.add_paragraph('quantum entanglement'); d.save(root/'paper.docx'); e.scan(); assert names(e.search('entanglement'))=={'paper.docx'}
def test_overlapping_roots(library):
    e,root=library; sub=root/'nested'; sub.mkdir(); (sub/'nested.txt').write_text('nested content'); e.scan(sub); assert e.stats()['documents']==4; e.remove_root(root); assert e.stats()['documents']==1
