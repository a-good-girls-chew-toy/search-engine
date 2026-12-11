"""Qt 6 desktop shell. Workers never access Qt widgets directly."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files
from pathlib import Path
import queue
import threading
import time

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QComboBox, QPushButton, QSplitter, QTableView, QHeaderView,
    QAbstractItemView, QPlainTextEdit, QFileDialog, QMessageBox, QDialog,
    QListWidget, QCheckBox, QProgressBar, QDialogButtonBox,
)


class ResultModel(QAbstractTableModel):
    """One model owns result ordering, independent of the view."""
    headers = ('File name', 'Type', 'Location')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.results = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.results)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.results):
            return None
        result = self.results[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return (result.name, result.extension.lstrip('.').upper(), str(Path(result.path).parent))[index.column()]
        if role == Qt.ItemDataRole.ToolTipRole:
            return result.path
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        return None

    def replace(self, results):
        self.beginResetModel()
        self.results = list(results)
        self.endResetModel()


def button(text, action, parent=None):
    widget = QPushButton(text, parent)
    widget.clicked.connect(lambda checked=False: action())
    return widget


def label(text, name=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    return widget


class ArchiveWindow(QMainWindow):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='archive-ui')
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.search_generation = self.preview_generation = 0
        self.scan_busy = False
        self.search_busy = False
        self.pending_search = None
        self.dialogs = set()
        self.setWindowTitle('Archive — local search')
        self.resize(1180, 740)
        self.setMinimumSize(760, 480)
        self._build()
        self.setStyleSheet(files('archive_search').joinpath('theme.qss').read_text(encoding='utf-8'))
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(300)
        self.debounce.timeout.connect(self.search)
        self.query.textChanged.connect(self.schedule_search)
        self.query.returnPressed.connect(self.search)
        self.mode.currentIndexChanged.connect(self.search)
        self.poll = QTimer(self)
        self.poll.setInterval(40)
        self.poll.timeout.connect(self.drain)
        self.poll.start()
        self.auto_timer = QTimer(self)
        self.auto_timer.setInterval(60_000)
        self.auto_timer.timeout.connect(self.tick)
        self.auto_timer.start()
        self.find_shortcut = QShortcut(QKeySequence('Ctrl+K'), self)
        self.find_shortcut.activated.connect(self.focus_search)
        self.search()
        self.query.setFocus()

    def _build(self):
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(14)
        header = QHBoxLayout()
        header.addWidget(label('ARCHIVE', 'brand'))
        header.addWidget(label('Your files, within reach.', 'muted'))
        header.addStretch()
        self.folders_button = button('Folders', self.manage_roots)
        self.add_button = button('+ Add folder', self.add_folder)
        self.add_button.setObjectName('primary')
        header.addWidget(self.folders_button)
        header.addWidget(self.add_button)
        layout.addLayout(header)

        searchbar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText('Search your files…  (Ctrl+K)')
        self.query.setClearButtonEnabled(True)
        self.query.setAccessibleName('Search query')
        self.mode = QComboBox()
        self.mode.addItems(['Keyword', 'Concept (LSA)'])
        self.mode.setAccessibleName('Search mode')
        searchbar.addWidget(self.query, 1)
        searchbar.addWidget(self.mode)
        searchbar.addWidget(button('Search', self.search))
        layout.addLayout(searchbar)
        hint = label('Try: eigenvector ext:pdf  ·  "linear algebra"  ·  matrix NOT java  ·  path:"Lecture notes"', 'muted')
        hint.setWordWrap(True)
        layout.addWidget(hint)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.count = label('SEARCH RESULTS', 'section')
        left_layout.addWidget(self.count)
        self.model = ResultModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(36)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        head.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        head.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(2, 150)
        self.table.selectionModel().selectionChanged.connect(self.select)
        self.table.doubleClicked.connect(lambda _: self.open_selected())
        left_layout.addWidget(self.table)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.addWidget(label('DOCUMENT PREVIEW', 'section'))
        self.heading = label('Select a file', 'previewHeading')
        self.heading.setWordWrap(True)
        self.pathlabel = label('', 'muted')
        self.pathlabel.setWordWrap(True)
        self.pathlabel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        right_layout.addWidget(self.heading)
        right_layout.addWidget(self.pathlabel)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText('Extracted text appears here.')
        right_layout.addWidget(self.preview, 1)
        self.open_button = button('Open original', self.open_selected)
        self.open_button.setEnabled(False)
        right_layout.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignRight)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([660, 440])
        layout.addWidget(splitter, 1)

        footer = QHBoxLayout()
        self.status = label('Add a folder to begin', 'muted')
        footer.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(120)
        self.progress.setTextVisible(False)
        self.progress.hide()
        footer.addWidget(self.progress)
        self.auto = QCheckBox('Auto rescan')
        self.auto.setChecked(True)
        footer.addWidget(self.auto)
        self.rescan_button = button('Rescan', self.scan)
        footer.addWidget(self.rescan_button)
        footer.addWidget(button('Duplicates', self.duplicates))
        layout.addLayout(footer)

    def focus_search(self):
        self.query.setFocus()
        self.query.selectAll()

    def submit(self, work, done, failed=None):
        if self.stop.is_set():
            return
        future = self.pool.submit(work)
        def completed(f):
            try:
                value = f.result()
            except Exception as exc:
                self.events.put((failed or self.error, str(exc)))
            else:
                self.events.put((done, value))
        future.add_done_callback(completed)

    def drain(self):
        # Bound the work in one event-loop tick, even during a large scan.
        until = time.monotonic() + .012
        while not self.stop.is_set() and time.monotonic() < until:
            try:
                callback, value = self.events.get_nowait()
            except queue.Empty:
                return
            callback(value)

    def error(self, message):
        self.status.setText(f'Error: {message}')

    def schedule_search(self, _text):
        self.search_generation += 1  # invalidate in-flight work immediately
        self.pending_search = None
        self.debounce.stop()
        if self.mode.currentIndex() == 0:
            self.debounce.start()

    def search(self, *_):
        self.debounce.stop()
        self.search_generation += 1
        self.pending_search = (self.search_generation, self.query.text(), self.mode.currentIndex() == 1)
        self._start_search()

    def _start_search(self):
        if self.search_busy or self.pending_search is None:
            return
        generation, query, semantic = self.pending_search
        self.pending_search = None
        self.search_busy = True
        started = time.monotonic()
        def work():
            results = self.engine.semantic(query) if semantic else self.engine.search(query)
            return results, self.engine.stats()
        def done(payload):
            self.search_busy = False
            if generation == self.search_generation:
                results, stats = payload
                self.preview_generation += 1
                self.model.replace(results)
                self.clear_preview()
                self.count.setText(f'SEARCH RESULTS  ·  {len(results)}')
                elapsed = (time.monotonic() - started) * 1000
                if not self.scan_busy:
                    self.status.setText(f'{stats["documents"]:,} indexed · {stats["roots"]} folders · {elapsed:.0f} ms')
            self._start_search()
        def failed(message):
            self.search_busy = False
            if generation == self.search_generation:
                self.error(message)
            self._start_search()
        self.submit(work, done, failed)

    def selected(self):
        rows = self.table.selectionModel().selectedRows()
        if rows and rows[0].row() < len(self.model.results):
            return self.model.results[rows[0].row()]
        return None

    def clear_preview(self):
        self.heading.setText('Select a file')
        self.pathlabel.clear()
        self.preview.clear()
        self.open_button.setEnabled(False)

    def select(self, *_):
        self.preview_generation += 1
        generation = self.preview_generation
        result = self.selected()
        if result is None:
            self.clear_preview()
            return
        self.heading.setText(result.name)
        self.pathlabel.setText(result.path)
        self.preview.setPlainText(result.snippet)
        self.open_button.setEnabled(True)
        def done(body):
            if generation == self.preview_generation:
                self.preview.setPlainText(result.snippet + '\n\n' + body[:100_000])
        self.submit(lambda: self.engine.preview(result.path), done,
                    lambda error: self.error(error) if generation == self.preview_generation else None)

    def open_selected(self):
        result = self.selected()
        if result is not None:
            if not Path(result.path).is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(result.path)):
                self.error(f'Could not open {result.path}')

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, 'Choose a folder to index')
        if folder:
            self.scan(folder)

    def _scan_state(self, busy):
        self.scan_busy = busy
        self.add_button.setEnabled(not busy)
        self.rescan_button.setEnabled(not busy)
        self.progress.setVisible(busy)
        if busy:
            self.progress.setRange(0, 0)
            self.status.setText('Scanning folders…')

    def scan(self, folder=None):
        if self.scan_busy:
            return
        self._scan_state(True)
        def progress(n, total):
            self.events.put((self._scan_progress, (n, total)))
        def done(report):
            self._scan_state(False)
            self.search()
            if report.errors:
                QMessageBox.warning(self, 'Indexing warnings', f'{len(report.errors)} files or folders could not be read.\n\n' + '\n'.join(report.errors[:6]))
        def failed(message):
            self._scan_state(False)
            self.error(message)
        self.submit(lambda: self.engine.scan(folder, stop=self.stop, progress=progress), done, failed)

    def _scan_progress(self, payload):
        n, total = payload
        self.progress.setRange(0, total)
        self.progress.setValue(n)
        self.status.setText(f'Indexing {n:,}/{total:,} changed files…')

    def tick(self):
        if self.auto.isChecked() and not self.scan_busy:
            self.scan()

    def _dialog(self, title, width, height):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(width, height)
        dialog.setStyleSheet(self.styleSheet())
        self.dialogs.add(dialog)
        dialog.finished.connect(lambda _: self.dialogs.discard(dialog))
        dialog.finished.connect(dialog.deleteLater)
        return dialog

    def manage_roots(self):
        dialog = self._dialog('Indexed folders', 680, 330)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label('Removing a folder only removes its index entries.', 'muted'))
        listing = QListWidget()
        layout.addWidget(listing)
        remove = button('Remove selected', lambda: remove_selected())
        remove.setEnabled(False)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dialog.reject)
        close.addButton(remove, QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(close)
        listing.itemSelectionChanged.connect(lambda: remove.setEnabled(listing.currentItem() is not None))
        def populate(roots):
            if dialog not in self.dialogs:
                return
            listing.clear()
            listing.addItems([str(root) for root in roots])
        def remove_selected():
            item = listing.currentItem()
            if item is None:
                return
            path = item.text()
            if QMessageBox.question(dialog, 'Remove folder', 'Remove its files from the index? Originals are untouched.') != QMessageBox.StandardButton.Yes:
                return
            remove.setEnabled(False)
            listing.setEnabled(False)
            def done(roots):
                if dialog in self.dialogs:
                    listing.setEnabled(True)
                    populate(roots)
                self.search()
            def failed(message):
                if dialog in self.dialogs:
                    listing.setEnabled(True)
                    remove.setEnabled(listing.currentItem() is not None)
                self.error(message)
            self.submit(lambda: (self.engine.remove_root(path), self.engine.roots())[1], done, failed)
        dialog.show()
        self.submit(self.engine.roots, populate)

    def duplicates(self):
        def show(groups):
            dialog = self._dialog('Exact duplicate files', 800, 480)
            layout = QVBoxLayout(dialog)
            layout.addWidget(label(f'{len(groups)} duplicate groups · SHA-256 · originals unchanged', 'section'))
            text = QPlainTextEdit()
            text.setReadOnly(True)
            text.setPlainText('\n\n'.join(f'Group {i} · {group[0][1]:,} bytes each\n' + '\n'.join(path for path, _ in group) for i, group in enumerate(groups, 1)) or 'No exact duplicates found.')
            layout.addWidget(text)
            close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            close.rejected.connect(dialog.reject)
            layout.addWidget(close)
            dialog.show()
        self.submit(self.engine.duplicates, show)

    def closeEvent(self, event):
        self.stop.set()
        self.debounce.stop()
        self.poll.stop()
        self.auto_timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)


def launch(engine):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName('Archive')
    app.setStyle('Fusion')
    window = ArchiveWindow(engine)
    window.show()
    app.exec()
