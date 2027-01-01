from PySide6.QtWidgets import QApplication,QToolButton,QToolBar
from src.battlefield_ui import BattlefieldView
from src.ui import MainWindow

def turn_actions(view):
    return next(button.menu() for button in view.findChildren(QToolButton) if button.text()=='回合與抽牌').actions()

def test_every_turn_menu_action_dispatches_once():
    app=QApplication.instance() or QApplication([]);view=BattlefieldView();calls=[]
    view.opening_requested.connect(lambda:calls.append('opening'));view.training_action.connect(calls.append)
    for action in turn_actions(view):action.trigger()
    assert calls==['opening','turn','draw','prize','reveal','briar_bonus']
    view.close()

def test_no_shortcut_toolbar_and_all_features_have_working_menus(tmp_path,monkeypatch):
    calls=[]
    def handler(method):
        def call(self):calls.append(method)
        return call
    for method in ('open_file','paste_data','start_analysis','undo'):
        monkeypatch.setattr(MainWindow,method,handler(method))
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'menus.db')
    assert not w.findChildren(QToolBar)
    menus={action.text():action.menu() for action in w.menuBar().actions()}
    imports=next(action.menu() for action in menus['檔案'].actions() if action.text()=='匯入')
    next(action for action in imports.actions() if 'JSON' in action.text()).trigger()
    next(action for action in imports.actions() if '貼上' in action.text()).trigger()
    next(action for action in imports.actions() if '網站' in action.text()).trigger()
    assert w.tabs.currentIndex()==w.deck_tab
    next(action for action in menus['分析'].actions() if action.text()=='開始／重新分析').trigger()
    next(action for action in menus['編輯'].actions() if action.text()=='復原').trigger()
    assert calls==['open_file','paste_data','start_analysis','undo']
    w.refresh();w.desktop_layout.set_theme(True);w.desktop_layout.details_mode(True)
    assert not w.findChildren(QToolBar)
    w.close()

def test_turn_menu_changes_real_game_and_keeps_setup_validation(tmp_path):
    from test_interactive_path import scenario
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'real-turn.db');w.commit(scenario());errors=[];w.show_error=errors.append
    commands={action.text():action for action in turn_actions(w.battlefield_view)}
    commands['測起手'].trigger();assert w.state.training['turn']==0 and sum(w.state.zones['hand'].values())==7
    before=w.state.to_dict();commands['開始／下個回合'].trigger()
    assert errors and '戰鬥場' in str(errors[-1]) and w.state.to_dict()==before
    basic=next(cid for cid,q in w.state.zones['hand'].items() if q and w.state.deck.cards[cid].kind=='basic_pokemon')
    w.commit(w.state.transfer(basic,'hand','active'))
    deck=w.state.deck_size();hand=sum(w.state.zones['hand'].values())
    commands['開始／下個回合'].trigger();assert w.state.training['turn']==1 and w.state.deck_size()==deck-1
    assert sum(w.state.zones['hand'].values())==hand+1
    commands['抽 1 張'].trigger();assert w.state.deck_size()==deck-2 and sum(w.state.zones['hand'].values())==hand+2
    commands['取 1 張獎賞'].trigger();assert w.state.unknown_prizes==5 and sum(w.state.zones['hand'].values())==hand+3
    commands['查看獎賞'].trigger();assert w.state.unknown_prizes==0 and sum(w.state.zones['prize'].values())==5
    commands['開始／下個回合'].trigger();assert w.state.training['turn']==2 and w.state.deck_size()==deck-3
    assert len(errors)==1
    w.state.validate();w.close();app.processEvents()

def test_31_saved_paths_remain_compatible_after_menu_only_release():
    from test_interactive_path import start
    from src.interactive_path import PathSession
    session=start();data=session.to_dict();data['version']='3.1'
    loaded=PathSession.from_dict(data)
    assert loaded.fingerprint()==session.fingerprint()
