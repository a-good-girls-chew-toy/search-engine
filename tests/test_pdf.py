import pytest
from archive_search.engine import Engine

def test_pdf_text(tmp_path):
    pypdf=pytest.importorskip('pypdf')
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    root=tmp_path/'docs'; root.mkdir()
    writer=pypdf.PdfWriter(); page=writer.add_blank_page(width=612,height=792)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    stream=DecodedStreamObject(); stream.set_data(b'BT /F1 12 Tf 20 700 Td (Fourier transform) Tj ET'); page[NameObject('/Contents')]=writer._add_object(stream)
    with (root/'lecture.pdf').open('wb') as f:writer.write(f)
    e=Engine(tmp_path/'index.sqlite3'); report=e.scan(root); assert not report.errors; assert e.search('Fourier')[0].name=='lecture.pdf'
