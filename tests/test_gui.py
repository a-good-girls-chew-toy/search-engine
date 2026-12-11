"""Qt smoke and asynchronous integration tests, runnable without a display."""
import os
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from archive_search.engine import Engine, Result
from archive_search.gui import ArchiveWindow, ResultModel


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def until(app, predicate, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(.01)
    pytest.fail('Timed out waiting for GUI state')


@pytest.fixture
def window(app, tmp_path):
    engine = Engine(tmp_path / 'index.sqlite3')
    folder = tmp_path / 'docs'
    folder.mkdir()
    (folder / 'matrix.txt').write_text('Eigenvectors are useful in linear algebra.')
    (folder / 'queue.txt').write_text('A queue is a FIFO data structure.')
    (folder / 'copy.txt').write_text('A queue is a FIFO data structure.')
    window = ArchiveWindow(engine)
    window.show()
    try:
        yield window, folder
    finally:
        window.close()
        window.pool.shutdown(wait=True, cancel_futures=True)
        app.processEvents()


def test_model(app):
    model = ResultModel()
    model.replace([Result('/tmp/example.txt', 'example.txt', '.txt', 'hello', 1.0)])
    assert model.rowCount() == 1
    assert model.columnCount() == 3
    assert model.data(model.index(0, 0)) == 'example.txt'
    assert model.data(model.index(0, 1)) == 'TXT'
    assert model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole) == '/tmp/example.txt'
    model.replace([])
    assert model.rowCount() == 0


def test_index_search_preview(app, window):
    gui, folder = window
    gui.scan(str(folder))
    until(app, lambda: not gui.scan_busy and gui.model.rowCount() == 3)
    gui.query.setText('eigenvectors')
    until(app, lambda: gui.model.rowCount() == 1 and gui.model.results[0].name == 'matrix.txt')
    gui.table.selectRow(0)
    until(app, lambda: '\n\nEigenvectors' in gui.preview.toPlainText())
    assert gui.open_button.isEnabled()
    assert gui.pathlabel.text().endswith('matrix.txt')
    gui.query.setText('queue')
    until(app, lambda: gui.model.rowCount() == 2)
    assert not gui.open_button.isEnabled()


def test_latest_query_and_dialogs(app, window):
    gui, folder = window
    gui.scan(str(folder))
    until(app, lambda: not gui.scan_busy and gui.model.rowCount() == 3)
    gui.query.setText('eigenvectors')
    gui.search()
    gui.query.setText('queue')
    gui.search()
    until(app, lambda: not gui.search_busy and gui.model.rowCount() == 2)
    gui.manage_roots()
    gui.duplicates()
    until(app, lambda: len(gui.dialogs) == 2)
    for dialog in list(gui.dialogs):
        dialog.reject()
    assert not gui.dialogs
