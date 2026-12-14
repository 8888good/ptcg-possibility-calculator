import time
import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication, QTableWidgetItem
from src.ui import MainWindow
from src.probability import Target


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_edit_undo_redo_async_save(app, state, tmp_path):
    w = MainWindow(tmp_path / 'ui.db')
    w.show()
    app.processEvents()
    w.commit(state)
    w.table.setItem(0, 3, QTableWidgetItem('1'))
    assert w.state.zones['hand']['a'] == 1
    w.undo()
    assert w.state.zones['hand'].get('a', 0) == 0
    w.redo()
    assert w.state.zones['hand']['a'] == 1
    w.targets = [Target(frozenset({'a'}))]
    w.analysis_model.setCurrentIndex(1)
    w.start_analysis()
    deadline = time.monotonic()+10
    while w.thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert w.thread is None
    assert w.report['result']['overall']['plans'][0]['probability'] == 1
    assert w.tabs.isEnabled()
    w.mode.setCurrentIndex(1)
    assert w.analysis_stale and w.report is not None
    w.save_session()
    assert len(w.repo.list_sessions()) == 1
    w.close()
    app.processEvents()


def test_async_website_import_and_failure_keeps_state(app, state, tmp_path, monkeypatch):
    w = MainWindow(tmp_path / 'network-ui.db')
    w.website_input.setText('turziW-cHLVVq-ydvpHm')
    monkeypatch.setattr('src.ui.import_website', lambda *args: state.clone())
    w.import_from_website()
    deadline = time.monotonic()+10
    while w.thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert w.thread is None
    assert w.state == state
    before = w.state.to_dict()
    errors = []
    w.show_error = errors.append
    def failure(*args):
        raise ValueError('模擬網站失敗')
    monkeypatch.setattr('src.ui.import_website', failure)
    w.import_from_website()
    deadline = time.monotonic()+10
    while w.thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert w.thread is None
    assert w.state.to_dict() == before
    assert errors and '模擬網站失敗' in errors[0]
    assert w.tabs.isEnabled()
    w.close()
    app.processEvents()
