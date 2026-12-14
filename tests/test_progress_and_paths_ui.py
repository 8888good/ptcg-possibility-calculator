from copy import deepcopy
import time,threading
from PySide6.QtCore import QThread,Qt,QCoreApplication,QEvent
from PySide6.QtWidgets import QApplication,QPushButton
from src.ui import MainWindow
from src.analysis_progress import ProgressReporter,work
from src.probability import Target
from test_interactive_path import scenario,draw_action
from test_typed_ui import fake_report

def wait(app,w,condition,seconds=15):
    deadline=time.monotonic()+seconds;ticks=0
    while not condition() and time.monotonic()<deadline:
        app.processEvents();time.sleep(.002);ticks+=1
    assert condition();return ticks

def test_real_work_percent_never_fake_100():
    events=[];r=ProgressReporter('x',events.append);r('模擬',5,10);r.last=0;r('模擬',10,10)
    assert events[0]['percentage']==50 and events[-1]['percentage'] is None
    assert all(e['percentage'] is None or e['percentage']<100 for e in events)

def test_duplicate_factories_removed_and_menu_enter_not_double_connected(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([]);calls=[]
    monkeypatch.setattr(MainWindow,'import_from_website',lambda self:calls.append(1))
    w=MainWindow(tmp_path/'clean.db');w.commit(scenario())
    banned={'復原','重做','從官方網站匯入','開啟牌組／牌局檔','貼上牌組資料','匯出牌組 CSV','儲存牌局','載入牌局','匯出牌局','匯出分析報告 JSON','使用此牌組 → 對戰桌面','計算達成機率並比較操作順序'}
    for _ in range(3):
        w.refresh();w.desktop_layout.set_theme(True);w.desktop_layout.details_mode(True);w.resize(1024,768)
    assert not banned.intersection(b.text() for b in w.findChildren(QPushButton))
    w.website_input.returnPressed.emit();assert calls==[1]
    assert w.desktop_layout.analysis_pages.tabText(0)=='機率統計' and w.desktop_layout.analysis_pages.tabText(1)=='互動式路徑'
    assert w.desktop_layout.analysis_pages.currentIndex()==0
    w.close();app.processEvents()

def test_cancel_keeps_complete_report_and_stale_signal_does_not_overwrite(tmp_path,monkeypatch):
    def calculate(state,targets,**kwargs):
        for i in range(1000):
            if kwargs['cancel']():raise InterruptedError('分析已取消。')
            work('執行策略模擬',i,1000);time.sleep(.001)
        return fake_report()
    monkeypatch.setattr('src.typed_probability.analyze_typed',calculate)
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'cancel.db');w.commit(scenario());w.targets=[Target(frozenset({'g'}))]
    old={'result':fake_report()};w.report=deepcopy(old);w.results.setPlainText('保留完整報告')
    w.start_analysis();job=w.active_analysis_id;w.accept_analysis('old-job',{})
    assert w.report==old
    w.cancel.click();assert wait(app,w,lambda:w.thread is None)>0
    assert w.report==old and w.results.toPlainText()=='保留完整報告'
    assert '取消' in w.progress_panel.stage.text() and w.progress_panel.bar.value()<1000
    w.accept_analysis(job,{});assert w.report==old
    w.close();app.processEvents()

def test_done_renders_on_gui_thread_and_reports_real_counts(tmp_path):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'thread.db');w.commit(scenario());w.targets=[Target(frozenset({'g'}))];w.samples.setValue(10)
    called=[];original=w.analysis_done
    def done(result):called.append(QThread.currentThread()==app.thread());original(result)
    w.analysis_done=done;w.start_analysis();wait(app,w,lambda:w.thread is None)
    assert called==[True] and w.progress_panel.bar.value()==1000 and w.report
    assert w.progress_panel.last['stage']=='整理完成，準備更新畫面'
    w.close();app.processEvents()

def test_background_path_selection_preserves_original_state_and_statistics(tmp_path):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'path.db');w.commit(scenario());w.targets=[Target(frozenset({'g'}))]
    w.context_turn.setValue(2);before=deepcopy(w.state.to_dict())
    page=w.desktop_layout.path_page;page.samples.setValue(10);page.cap.setValue(16);page.create_session()
    wait(app,w,lambda:w.thread is None);assert page.session and page.session.current.analysis
    report=deepcopy(w.report)
    page.transformed(lambda s:s.act(draw_action(s)));wait(app,w,lambda:page.thread is None)
    assert page.session.current.random_kind=='draw' and page.spins
    for cid,spin in page.spins.items():spin.setValue({'g':1,'u':1,'e':1}.get(cid,0))
    page.confirm();wait(app,w,lambda:page.thread is None)
    assert page.session.current.analysis['current_turn']==1
    assert w.state.to_dict()==before and w.report==report
    assert '路徑累積機率' in page.summary.toPlainText()
    page.previous();assert page.session.current.random_kind=='draw'
    w.close();app.processEvents()
