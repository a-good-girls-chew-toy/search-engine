# Architecture

```mermaid
flowchart LR
    GUI[Qt 6 desktop interface] --> E[Python engine]
    CLI[Command line] --> E
    E --> Q[Safe query compiler]
    Q --> F[SQLite FTS5 / BM25]
    E --> C[Parallel crawler]
    C --> P[Text / PDF / DOCX parsers]
    P --> D[(SQLite document store)]
    D -->|Triggers| F
    D --> L[TF-IDF + truncated SVD]
    D --> H[SHA-256 duplicate groups]
```

## Design decisions

- SQLite is the source of truth. External-content FTS5 tables are synchronised by insert, update and delete triggers; WAL permits readers during batched writes. Each operation owns and closes its connection.
- Files are only read from explicitly registered roots. The scanner compares file metadata, extracts modified documents in bounded batches on a thread pool, hashes raw bytes and upserts records. A full successful scan reconciles missing files. A process-local lock serialises scanning and root removal.
- Keyword ranking uses SQLite's BM25 with 4:1 filename/body weighting. Fuzzy search queries the term vocabulary only when a single exact word fails. The query compiler quotes user terms and SQL parameters carry all external values.
- Concept mode builds a sparse TF-IDF term-document matrix, reduces dimensionality through truncated SVD, normalises vectors and ranks dot products. This is corpus-dependent latent semantic analysis, not a pretrained embedding model. It uses at most 2,000 files and 20,000 characters per file.
- The PySide6 GUI thread owns widgets and the QAbstractTableModel. Worker completions enter a thread-safe queue drained by a QTimer. Keyword typing is debounced; only one search executes at a time and at most one newest query is pending. Generation counters suppress stale search and preview results. A second timer handles opt-out periodic scans. QSS separates styling from UI code. The CLI never imports Qt except when launching the GUI.

## Future work

Native filesystem notifications, persistent semantic index, richer Boolean syntax, OCR, better international tokenisation, index encryption, and platform installers. Cross-process concurrent indexing is not explicitly coordinated beyond SQLite locking; use a single scanning process per database.
