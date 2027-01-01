from copy import deepcopy
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from src.ui import MainWindow
from src.interactive_path import PathSession,PathNodeType
from src.probability import Target
from test_stages_limits_horizon import cost_state
from test_progress_and_paths_ui import wait

def window(tmp_path):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'buttons36.db');w.commit(cost_state());w.targets=[Target(frozenset({'g'}))]
    page=w.desktop_layout.path_page;page.session=PathSession(w.state,w.targets);page.stale=False;page.refresh()
    w.show();w.tabs.setCurrentIndex(w.analysis_tab);w.desktop_layout.analysis_pages.setCurrentIndex(1);app.processEvents()
    row=next(i for i in range(page.actions.count()) if page.actions.item(i).data(Qt.ItemDataRole.UserRole)[1]=='u');page.actions.setCurrentRow(row)
    return app,w,page

def test_actual_click_transition_survives_estimation_timeout_and_reuses_node(tmp_path,monkeypatch):
    app,w,page=window(tmp_path);before=deepcopy(w.state.to_dict())
    def timeout(*args,**kwargs):raise TimeoutError('測試後續估計逾時')
    monkeypatch.setattr(PathSession,'evaluate',timeout)
    QTest.mouseClick(page.choose,Qt.MouseButton.LeftButton);QTest.mouseClick(page.choose,Qt.MouseButton.LeftButton)
    wait(app,w,lambda:page.thread is None)
    assert page.session.current.node_type==PathNodeType.COST_SELECTION and len(page.session.nodes)==2
    assert '行動已完成' in page.progress.stage.text() and page.session.current.analysis['selected'] is None
    assert not page.choose.isEnabled() and '尚需選擇 2 張' in page.total.text()
    page.spins['e'].setValue(2);assert page.choose.isEnabled()
    page.previous();page.actions.setCurrentRow(next(i for i in range(page.actions.count()) if page.actions.item(i).data(Qt.ItemDataRole.UserRole)[1]=='u'))
    QTest.mouseClick(page.choose,Qt.MouseButton.LeftButton);assert page.thread is None and len(page.session.nodes)==2
    assert w.state.to_dict()==before
    w.close();app.processEvents()

def test_failed_transition_restores_execution_and_page_switch_does_not_unbind(tmp_path):
    app,w,page=window(tmp_path);original=page.session.current_id
    def fail(cancel):raise ValueError('測試不合法行動')
    page.start(fail);wait(app,w,lambda:page.thread is None)
    assert page.session.current_id==original and page.choose.isEnabled() and not page.busy
    w.desktop_layout.analysis_pages.setCurrentIndex(0);w.desktop_layout.analysis_pages.setCurrentIndex(1)
    assert page.choose.isEnabled() and '測試不合法行動' in page.progress.stage.text()
    w.close();app.processEvents()
