"""Safe FTS5 query compilation; no raw SQL or raw FTS syntax is accepted."""
import re
from dataclasses import dataclass

TOKEN = re.compile(r'(?:(?:ext|path):)?"[^"]*"|[^\s"]+', re.I)

@dataclass(frozen=True)
class Query:
    match: str
    extensions: tuple[str, ...]
    paths: tuple[str, ...]
    words: tuple[str, ...]


def parse(raw: str) -> Query:
    if len(raw) > 1000:
        raise ValueError('Query must be at most 1000 characters')
    if raw.count('"') % 2:
        raise ValueError('Unclosed quotation mark')
    terms, extensions, paths, words = [], [], [], []
    for token in TOKEN.findall(raw):
        key, sep, val = token.partition(':')
        if sep and key.lower() in ('ext','path'):
            val = val.strip('"')
            if not val:
                raise ValueError('Empty filter')
            if key.lower() == 'ext':
                extensions.append('.' + val.lower().lstrip('.'))
            else:
                paths.append(val)
            continue
        if token in ('AND','OR','NOT'):
            if not terms or terms[-1] in ('AND','OR','NOT'):
                raise ValueError('Boolean operator needs a preceding term')
            terms.append(token)
            continue
        prefix = token.endswith('*') and not token.startswith('"')
        value = (token[:-1] if prefix else token).strip('"')
        if not re.search(r'\w', value):
            continue
        if terms and terms[-1] not in ('AND','OR','NOT'):
            terms.append('AND')
        terms.append('"' + value.replace('"','""') + '"' + ('*' if prefix else ''))
        words.append(value)
    if terms and terms[-1] in ('AND','OR','NOT'):
        raise ValueError('Query cannot end with an operator')
    return Query(' '.join(terms), tuple(extensions), tuple(paths), tuple(words))
