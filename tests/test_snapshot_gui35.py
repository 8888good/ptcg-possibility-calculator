from copy import deepcopy
from PySide6.QtCore import Qt,QPoint
from PySide6.QtWidgets import QApplication,QPushButton,QTextEdit
from src.ui import MainWindow
from src.probability import Target
from test_stages_limits_horizon import cost_state
from test_progress_and_paths_ui import wait

def window(tmp_path):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'snapshot35.db');w.commit(cost_state())
    w.targets=[Target(frozenset({'g'})),Target(frozenset({'u'}),goal='hold_at_end_of_turn')];w.refresh_targets();w.samples.setValue(100)
    return app,w

def test_stale_result_keeps_original_inputs_and_reanalysis_replaces_all_views(tmp_path):
    app,w=window(tmp_path);w.start_analysis();wait(app,w,lambda:w.thread is None)
    shell=w.desktop_layout;old=w.analysis_result;report=deepcopy(w.report);old_text=shell.conditions.summary.text()
    w.targets=[Target(frozenset({'d'}),count=2)];w.refresh_targets();w.invalidate()
    assert w.analysis_stale and shell.path_page.stale and w.report==report
    assert shell.conditions.summary.text()==old_text and '過期' in shell.conditions.heading.text()
    assert '過期' in shell.strategy_conditions.text() and not shell.path_page.choose.isEnabled()
    shell.analysis_pages.setCurrentIndex(1);assert w.analysis_result is old
    w.start_analysis();wait(app,w,lambda:w.thread is None)
    assert not w.analysis_stale and not shell.path_page.stale and w.analysis_result is not old
    assert shell.path_page.session.analysis_id==w.analysis_result.analysis_id
    assert '測試抽三張卡 ×2' in shell.conditions.summary.text()
    assert w.report['input_snapshot']==w.analysis_result.input_snapshot.to_dict()
    assert shell.statistics.table.rowCount()==1
    w.close();app.processEvents()

def test_snapshot_names_and_zero_targets_remain_and_menus_do_not_duplicate(tmp_path):
    app,w=window(tmp_path);w.targets=[Target(frozenset({'g'}),count=60)];w.refresh_targets()
    w.start_analysis();wait(app,w,lambda:w.thread is None)
    shell=w.desktop_layout;assert shell.statistics.table.rowCount()==1
    assert shell.statistics.table.item(0,5).text()=='0.0%'
    assert '路徑測試目標 ×60' in shell.conditions.summary.text()
    assert not hasattr(w,'result_tabs')
    before=len(w.findChildren(QTextEdit))
    for _ in range(3):shell.render();shell.set_theme(True);shell.set_theme(False)
    assert len(w.findChildren(QTextEdit))==before
    assert [w.tabs.tabText(i) for i in range(4)]==['牌組管理','牌局設定','機率分析','推薦策略']
    assert shell.goal_section.isAncestorOf(w.target_list) and w.battle_page.isAncestorOf(w.samples)
    assert w.deck_page.isAncestorOf(shell.deck_list) and w.battle_page.isAncestorOf(w.table)
    w.close();app.processEvents()

def test_three_stage_path_footer_remains_visible_and_choices_are_filtered_by_stage(tmp_path):
    app,w=window(tmp_path);w.start_analysis();wait(app,w,lambda:w.thread is None)
    w.show();w.tabs.setCurrentIndex(w.analysis_tab);shell=w.desktop_layout;shell.analysis_pages.setCurrentIndex(1)
    page=shell.path_page
    for width,height in [(1024,768),(1280,720),(1366,768),(1920,1080)]:
        w.resize(width,height);app.processEvents()
        point=page.choose.mapTo(w,QPoint(0,0));assert point.y()+page.choose.height()<=w.height()
        assert point.x()+page.choose.width()<=w.width()
    row=next(i for i in range(page.actions.count()) if page.actions.item(i).data(Qt.ItemDataRole.UserRole)[1]=='u')
    page.actions.setCurrentRow(row);page.confirm();wait(app,w,lambda:page.thread is None)
    assert page.counts.isVisible() and not page.actions.isVisible() and not page.choose.isEnabled()
    assert page.spins['u'].maximum()==1 and page.spins['e'].maximum()==2
    page.spins['e'].setValue(2);assert page.choose.isEnabled()
    page.confirm();wait(app,w,lambda:page.thread is None)
    assert page.session.current.random_kind=='inspection' and page.actions.isVisible() and not page.counts.isVisible()
    assert not any(c in page.shared_label.text() for c in [w.analysis_result.analysis_id,w.analysis_result.analysis_id[:8]])
    page.previous();assert '棄牌' in page.choose.text()
    w.close();app.processEvents()

def test_supporter_current_use_is_not_relabelled_from_a_future_deadline(tmp_path):
    from test_typed_ui import fake_report
    app,w=window(tmp_path);r=fake_report();t=r['targets'][0];t.update(category='支援者',horizon='next_turn_end')
    t['deadlines']['current_turn'].update(legally_usable=.25,successfully_played=.1)
    t['deadlines']['next_turn_end'].update(legally_usable=.8,successfully_played=.8)
    w.report={'state':w.state.to_dict(),'result':r};w.desktop_layout.render()
    assert w.desktop_layout.statistics.table.item(0,6).text()=='25.0%／10.0%'
    w.close();app.processEvents()

def test_loaded_external_path_displays_its_own_snapshot_and_keeps_original_statistics(tmp_path):
    from src.shared_analysis import analyze
    from src.interactive_path import PathSession
    app,w=window(tmp_path);a=analyze(w.state,[Target(frozenset({'g'}))],samples=3)
    w.analysis_result=a;w.report={'state':a.input_snapshot.to_dict()['state'],'result':a.probability_report}
    shell=w.desktop_layout;shell.path_page.bind(a);shell.analysis_ready();original=deepcopy(w.report)
    external=PathSession(w.state,[Target(frozenset({'u'}))],seed=711)
    external=PathSession.from_dict(external.to_dict());shell.path_page.session=external
    assert external.input_snapshot.to_dict()['parameters']['seed']==711
    shell.analysis_pages.setCurrentIndex(1);shell.analysis_view_changed(1)
    assert '高級球 ×1' in shell.conditions.summary.text() and '載入路徑' in shell.conditions.heading.text()
    shell.analysis_pages.setCurrentIndex(0)
    assert '路徑測試目標 ×1' in shell.conditions.summary.text() and w.report==original
    w.close();app.processEvents()
