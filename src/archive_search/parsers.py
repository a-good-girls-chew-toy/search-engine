from pathlib import Path
import io
import hashlib

TEXT = {'.txt','.md','.rst','.py','.java','.js','.ts','.tsx','.jsx','.html','.css','.json','.yaml','.yml','.toml','.ini','.cfg','.csv','.tsv','.sql','.xml','.c','.cpp','.h','.hpp','.rs','.go','.sh','.ps1','.tex','.log','.rb','.kt','.swift','.ipynb'}
SUPPORTED = TEXT | {'.pdf','.docx'}
MAX_BYTES = 20 * 1024 * 1024
MAX_CHARS = 1_000_000


def extract(path: Path) -> tuple[str, str]:
    with path.open('rb') as file:
        data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError('file exceeds 20 MiB limit')
    ext = path.suffix.lower()
    if ext == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        parts = []
        length = 0
        for page in reader.pages:
            part = page.extract_text() or ''
            parts.append(part)
            length += len(part)
            if length >= MAX_CHARS:
                break
        body = '\n'.join(parts)
    elif ext == '.docx':
        from docx import Document
        doc = Document(io.BytesIO(data))
        body = '\n'.join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    else:
        if data.startswith((b'\xff\xfe', b'\xfe\xff')):
            body = data.decode('utf-16', errors='replace')
        else:
            if b'\x00' in data[:4096]:
                raise ValueError('binary data')
            body = data.decode('utf-8-sig', errors='replace')
    return body[:MAX_CHARS], hashlib.sha256(data).hexdigest()
