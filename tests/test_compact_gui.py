import copy,math
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QTextEdit
from src.ui import MainWindow
from src import compact_presentation as view
from src.display_formatters import percent,label,METHODS
from test_typed_ui import fake_report

def test_percent_tiny_unknown_and_labels():
    assert percent(.00004)=='<0.1%'
    assert percent(0)=='0.0%' and percent(None)=='N/A'
    assert percent(math.nan)=='未確認'
    from src.analysis_models import AcquisitionMethod
    assert label(AcquisitionMethod.DECK_SEARCH,METHODS)=='牌庫檢索至手牌'

def test_filters_raw_positive_not_rounded_and_preserves_results():
    r=fake_report();t=r['targets'][0];t['first_methods'].update(ability_draw=.00004,discard_recovery=0)
    old=copy.deepcopy(r);html=view.summary(r)
    assert '&lt;0.1%' in html and '棄牌堆回收至手牌' not in html
    assert '可使用' in html and 'N/A' in html
    assert '棄牌堆回收至手牌' in view.summary(r,show_zero=True)
    assert r==old

def test_external_names_are_escaped_and_no_raw_objects():
    r=fake_report();r['targets'][0]['name']='<img src=x> & 卡牌'
    html=view.summary(r)
    assert '&lt;img src=x&gt;' in html and '<img src=x>' not in html
    assert 'resource_cost' not in view.useful_cards(r,{})

@pytest.mark.parametrize('width,height',[(1024,768),(1280,720),(1366,768),(1600,900),(1920,1080)])
def test_window_sizes_split_scroll_menu_and_repeated_render(tmp_path,width,height):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/f'{width}.db');w.resize(width,height);w.show();app.processEvents()
    shell=w.desktop_layout
    assert w.tabs.count()==4 and w.tabs.tabText(3)=='推薦策略'
    w.tabs.setCurrentIndex(w.analysis_tab);shell.analysis_pages.setCurrentIndex(1);app.processEvents()
    assert shell.path_page.split.orientation()==(Qt.Orientation.Vertical if shell.path_page.width()<1050 else Qt.Orientation.Horizontal)
    assert shell.setup_scroll.widgetResizable() and shell.right_scroll.widgetResizable()
    titles=[a.text() for a in w.menuBar().actions()]
    assert all(t in titles for t in ['檔案','編輯','分析','檢視','工具'])
    w.report={'state':w.state.to_dict(),'result':fake_report()};before=copy.deepcopy(w.report)
    count=len(w.findChildren(QTextEdit))
    for _ in range(8):shell.render();shell.zero.setChecked(not shell.zero.isChecked());shell.details_mode(not shell.detailed)
    assert len(w.findChildren(QTextEdit))==count and w.report==before
    assert len(shell.recommendations.panels)==2 and not hasattr(shell,'strategy_table')
    assert shell.path_page.split.width()<=w.width()
    assert not hasattr(w,'result_tabs')
    w.close();app.processEvents()

def test_core_zero_remains_and_unknown_warning_not_impossible():
    r=fake_report();data=r['targets'][0]['deadlines']['current_turn'];data.update(total_acquisition=0,legally_usable=0)
    r['targets'][0]['first_methods']={k:0 for k in r['targets'][0]['first_methods']}
    html=view.summary(r)
    assert '0.0%' in html and '可使用' in html and '可能尚未完整' in html

def test_recommended_card_limit_and_more():
    r=fake_report();events=[];names={str(i):f'卡{i}' for i in range(8)}
    for cid in names:events.append(dict(kind='CardPlayed',card_id=cid,source_card_id=cid))
    r['strategies'][0]['examples']=[dict(success=True,events=events)]
    assert '卡4' in view.useful_cards(r,names) and '卡5' not in view.useful_cards(r,names)
    assert '卡7' in view.useful_cards(r,names,True)

def test_menu_actions_dispatch_and_zero_modes_sync(tmp_path,monkeypatch):
    calls=[]
    monkeypatch.setattr(MainWindow,'open_file',lambda self:calls.append('import'))
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'menus.db')
    file=w.menuBar().actions()[0].menu();imports=next(a.menu() for a in file.actions() if a.text()=='匯入')
    next(a for a in imports.actions() if 'JSON' in a.text()).trigger()
    assert calls==['import']
    w.desktop_layout.zero_action.setChecked(True);w.desktop_layout.zero_action.trigger()
    w.desktop_layout.zero.setChecked(True);assert w.desktop_layout.zero_action.isChecked()
    w.set_busy(True);assert w.desktop_layout.cancel_action.isEnabled() and not w.menuBar().isEnabled()
    w.set_busy(False);assert not w.desktop_layout.cancel_action.isEnabled()
    w.close()

def test_sort_percent_is_numeric():
    from src.desktop_layout import RateItem
    a=RateItem('100%');a.setData(Qt.ItemDataRole.UserRole,1.)
    b=RateItem('20%');b.setData(Qt.ItemDataRole.UserRole,.2)
    assert b<a and not a<b

def test_zero_core_and_optional_category_fields():
    r=fake_report();t=r['targets'][0];t['category']='寶可夢'
    t['deadlines']['current_turn'].update(total_acquisition=0,legally_usable=0,successfully_entered=.25,successfully_evolved=None)
    html=view.summary(r)
    assert '成功進場' in html and '成功進化' not in html and '0.0%' in html

def test_display_modes_and_horizon_use_cached_values(tmp_path):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'cache.db')
    r=fake_report();r['targets'][0]['deadlines']['next_turn_end']['total_acquisition']=.8
    r['targets'][0]['horizon']='next_turn_end';w.report={'state':w.state.to_dict(),'result':r};old=copy.deepcopy(r)
    w.desktop_layout.render()
    assert '80.0%' in w.results.toPlainText()
    w.desktop_layout.details_mode(True);assert w.desktop_layout.statistics.detail_fold.button.isChecked()
    assert 'resource_cost' not in w.desktop_layout.strategy_steps.toPlainText()
    assert '{' not in w.desktop_layout.strategy_steps.toPlainText()
    assert len(w.desktop_layout.recommendations.panels)==2
    w.desktop_layout.details_mode(False);assert not w.desktop_layout.statistics.detail_fold.button.isChecked()
    assert r==old;w.close()

def test_clear_confirm_preserves_when_cancelled(tmp_path,state):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'clear.db');w.commit(state)
    old=w.state.to_dict();w.desktop_layout.confirm=lambda _:False
    w.desktop_layout.clear_game();w.desktop_layout.new_deck()
    assert w.state.to_dict()==old;w.close()
