import json
import pytest
from src.importers import import_text


def test_analysis_report_restores_complete_state_without_using_old_results(state):
    from src.training import deal_opening
    state=deal_opening(state,seed=17,first_player=True)
    report={'app_version':'2.6','state':state.to_dict(),'targets':[{'ids':['missing-old-target']}],
            'result':{'goal_probability':1},'manual_context':{'turn':99}}
    loaded=import_text('\ufeff'+json.dumps(report,ensure_ascii=False))
    assert loaded.to_dict()==state.to_dict()
    assert loaded.training['turn']==0 and len(loaded.training['prizes'])==6


def test_invalid_embedded_state_is_not_accepted_as_a_deck(state):
    data=state.to_dict();data['zones']['hand']={'a':5}
    with pytest.raises(ValueError,match='分配到各區域'):
        import_text(json.dumps({'state':data,'cards':[]}))
    data['schema_version']=2
    with pytest.raises(ValueError,match='不支援的檔案版本'):
        import_text(json.dumps({'state':data}))


def test_import_menu_loads_report_and_preserves_undo_on_failure(state,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QApplication,QFileDialog
    from src.ui import MainWindow
    app=QApplication.instance() or QApplication([])
    w=MainWindow(tmp_path/'sessions.db');errors=[];w.show_error=errors.append
    original=w.state.to_dict()
    state=state.transfer('b','deck','active');state=state.transfer('a','deck','hand')
    file=tmp_path/'4.json';file.write_text(json.dumps({'state':state.to_dict(),'result':{'old':True}}),encoding='utf-8-sig')
    monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *a,**k:(str(file),''))
    file_menu=next(a.menu() for a in w.menuBar().actions() if a.text()=='檔案')
    imports=next(a.menu() for a in file_menu.actions() if a.text()=='匯入')
    next(a for a in imports.actions() if 'JSON' in a.text()).trigger()
    assert not errors and w.state.to_dict()==state.to_dict()
    assert w.tabs.currentIndex()==w.battle_tab
    assert '4.json' in w.status.text() and w.status.toolTip()==str(file.resolve())
    assert w.report is None
    before=w.state.to_dict();undo_count=len(w.undo_stack)
    bad=state.to_dict();bad['zones']['hand']['a']=5
    file.write_text(json.dumps({'state':bad}),encoding='utf-8')
    w.open_file()
    assert errors and w.state.to_dict()==before and len(w.undo_stack)==undo_count
    w.undo();assert w.state.to_dict()==original
    w.close();app.processEvents()
