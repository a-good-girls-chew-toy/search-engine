# Archive

**Your files, within reach.** A private, local-first desktop search engine for documents, notes and code. No account, server, API key or cloud indexing required.

## Quick start

Requires Python 3.10+ with SQLite FTS5. The desktop interface uses PySide6 (Qt 6), installed by the `gui` extra. The CLI is still usable without Qt. On Linux, Qt may also require your distribution’s XCB or Wayland runtime libraries. From the extracted repository:

```sh
python -m venv .venv
```

Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[gui,documents,semantic]"
.\.venv\Scripts\python.exe -m archive_search
```

macOS / Linux:

```sh
.venv/bin/python -m pip install -e ".[gui,documents,semantic]"
.venv/bin/python -m archive_search
```

Click **Add folder**, choose a directory you trust, and search. The optional `documents` extra enables PDF/DOCX; `semantic` enables concept ranking. For plain-text and code search using the CLI, `pip install -e .` is enough. Use `pip install -e ".[gui]"` for the desktop without the document and semantic extras. Dependency installation requires internet or a local package cache; the application itself does not use a network connection.

## Qt desktop (v0.2.0)

The Tkinter shell has been replaced with PySide6: a model/view results table, adjustable splitter, plain-text preview, scan progress, keyboard search shortcut (Ctrl+K), folder management and duplicate browser. Keyword search is debounced and concurrent search requests are coalesced; stale search and preview results are ignored. The engine, CLI and SQLite schema are unchanged, so existing indexes are compatible. The stylesheet lives in `src/archive_search/theme.qss`.

## Features

- BM25 full-text relevance with extra weight for filenames, phrase and prefix searches.
- Boolean AND/OR/NOT, extension and path filters, and single-word fuzzy fallback.
- Optional latent semantic analysis (TF-IDF, truncated SVD, cosine similarity), computed on demand across up to 2,000 recent matching documents. Not a neural embedding model.
- Parallel document extraction; incremental metadata-based scans; deletion reconciliation and periodic rescans every 60 seconds while the GUI runs.
- SQLite FTS5 index, SHA-256 duplicate detection, text preview and opening originals.
- CLI, JSON output, and GitHub Actions test matrix.

## Query examples

| Query | Meaning |
| --- | --- |
| `eigenvectors` | Search file names and contents |
| `"linear algebra" ext:pdf` | Exact phrase in PDF files |
| `matrix NOT java` | Matrix matches excluding Java matches |
| `queue OR stack` | Either word |
| `eigenv*` | Word prefix |
| `path:"Lecture notes" ext:md` | Restrict by path and extension |
| `eigenvectrs` | Typo fallback if no exact result |

Uppercase Boolean operators follow SQLite FTS5 precedence (NOT, AND, OR); parentheses are not supported. Concept mode uses the query words as a bag of terms and honours file filters, but does not enforce Boolean/phrase semantics. Results are capped at 100 in the GUI; narrow with filters.

## Command line

```sh
archive-search index ~/Documents
archive-search search '"linear algebra" ext:pdf'
archive-search search 'matrix decomposition' --semantic --json
archive-search stats
archive-search duplicates
archive-search roots
archive-search remove ~/Documents
```

Use `archive-search --db /path/to/index.sqlite3 ...` to choose a separate index. Default: `%LOCALAPPDATA%/Archive/index.sqlite3` on Windows, `~/Library/Application Support/Archive/index.sqlite3` on macOS and `~/.local/share/Archive/index.sqlite3` on Linux.

## Privacy and limitations

Archive copies extracted text, names, paths and hashes into a local **unencrypted** database. Choose folders carefully, especially on shared computers; the index can contain sensitive material. Only index files you trust. Removing a folder removes its logical records, but is not secure erasure of SQLite/WAL or backups. To discard the index, close Archive and remove its database directory; originals remain untouched. Archive never deletes or modifies original files.

Text extraction is limited to 20 MiB per file and the first million characters. Image-only PDFs need external OCR, which is not included. Hidden files/directories, symlinks, common dependency folders and build folders are skipped. Changes are detected by size and nanosecond modification time; files with identical metadata after changes require rebuilding the index. Unreadable or offline folders suppress stale-entry deletion for that scan to prevent accidental data loss; failed re-extraction can leave an older cached version until a successful rescan. Scans are polling-based, not real-time native file watching. Concept search is intentionally bounded and rebuilt per query. No installer or signed executable is included.

## Development

```sh
python -m pip install -e ".[gui,documents,semantic,dev]"
python -m pytest -q
python benchmarks/benchmark.py --files 1000
```

Qt tests use the offscreen platform in CI. To run them headlessly on Linux/macOS, set `QT_QPA_PLATFORM=offscreen` before pytest (on PowerShell: `$env:QT_QPA_PLATFORM = "offscreen"`). Qt tests skip if PySide6 is absent. The port was syntax-checked and the engine suite run locally, but Qt could not be installed in the build environment, so actual GUI execution and appearance remain unverified.

See [architecture](docs/architecture.md) for implementation details. CI configuration is included; GitHub-hosted CI has not been run yet.
