from PySide6.QtWidgets import QApplication, QPushButton, QInputDialog, QMessageBox
from src.ui import MainWindow
from src.training import apply_effect
from test_advanced import world, E, RIOLU, MOON, SUN, MEOW


def make_window(tmp_path):
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path/'layout.db')
    w.analysis_model.setCurrentIndex(0)
    w.commit(world())
    return app,w


def test_analysis_exports_actual_training_context_instead_of_hidden_manual_controls(tmp_path):
    import time
    app,w=make_window(tmp_path)
    w.state.training['first_player']=True
    w.state.training['turn']=1
    w.context_first.setCurrentIndex(0)
    add_condition(w,RIOLU)
    w.samples.setValue(10)
    w.start_analysis();deadline=time.monotonic()+30
    while w.thread is not None and time.monotonic()<deadline:
        app.processEvents();time.sleep(.01)
    assert w.report and w.report['manual_context'] is None
    assert w.report['context_source']=='training'
    assert w.report['effective_context']['first_player'] is True
    assert w.report['result']['initial_supporter_slot']['allowed'] is False
    w.close();app.processEvents()


def add_condition(w,cid):
    w.available.clearSelection()
    w.available.setCurrentRow(w.ids.index(cid))
    w.add_target()


def delete_row(w,index):
    row = w.target_list.itemWidget(w.target_list.item(index))
    row.findChild(QPushButton,f'delete_target_{index}').click()


def test_first_condition_can_be_deleted_without_manual_selection(tmp_path):
    app,w = make_window(tmp_path)
    add_condition(w,RIOLU)
    assert w.target_list.currentRow() == 0
    w.target_list.setCurrentRow(-1)
    w.report = {'stale':True}
    delete_row(w,0)
    assert w.targets == [] and w.target_list.count() == 0
    assert w.analysis_stale and w.report is not None
    add_condition(w,RIOLU)
    w.target_list.setCurrentRow(-1)
    w.remove_target()
    assert w.targets == []
    w.close()
    app.processEvents()


def test_delete_first_middle_last_and_preserve_selection(tmp_path):
    app,w = make_window(tmp_path)
    for cid in (RIOLU,MOON,SUN): add_condition(w,cid)
    w.target_list.setCurrentRow(1)
    w.refresh()
    assert w.target_list.currentRow() == 1
    delete_row(w,0)
    assert [t.ids for t in w.targets] == [frozenset({MOON}),frozenset({SUN})]
    add_condition(w,RIOLU)
    delete_row(w,1)
    assert [t.ids for t in w.targets] == [frozenset({MOON}),frozenset({RIOLU})]
    delete_row(w,1)
    delete_row(w,0)
    assert not w.targets
    w.close()
    app.processEvents()


def test_import_and_battle_are_separate_pages(tmp_path):
    app,w = make_window(tmp_path)
    assert w.tabs.count() == 4
    assert w.deck_tab == 0 and w.battle_tab == 1
    assert w.tabs.currentIndex() == w.deck_tab
    assert w.deck_page.isAncestorOf(w.website_input)
    assert w.deck_page.isAncestorOf(w.desktop_layout.deck_list) and w.battle_page.isAncestorOf(w.table)
    assert not w.battle_page.isAncestorOf(w.website_input)
    assert w.battle_page.isAncestorOf(w.battlefield_view)
    titles = {button.text() for button in w.battle_page.findChildren(QPushButton)}
    assert not {'使用卡牌效果','使用場上特性','移動卡牌','開啟牌組／牌局檔'} & titles
    w.tabs.setCurrentIndex(w.deck_tab)
    before = w.state.to_dict()
    w.go_to_battle()
    assert w.tabs.currentIndex() == w.battle_tab
    assert w.state.to_dict() == before
    w.close()
    app.processEvents()


def test_ability_button_is_on_pokemon_and_shared_limit_updates(tmp_path):
    app,w = make_window(tmp_path)
    w.commit(world(hand={E:2},board={'active':{RIOLU:1},'bench1':{MOON:1},'bench2':{SUN:1},'bench3':{MOON:1}}))
    frame = w.battlefield_view.frames['bench1']
    ability = frame.findChild(QPushButton,f'ability_bench1_{MOON}')
    assert ability is not None and ability.isEnabled()
    ability.click()
    assert w.state.training['abilities_used']['moon_cycle']
    assert sum(w.state.zones['hand'].values()) == 4
    for slot in ('bench1','bench3'):
        button = w.battlefield_view.frames[slot].findChildren(QPushButton)
        current = [b for b in button if b.objectName() == f'ability_{slot}_{MOON}' and b.text() == '已用']
        assert current and not current[-1].isEnabled()
    w.close()
    app.processEvents()


def test_meow_enters_without_popup_and_has_local_trigger(tmp_path,monkeypatch):
    app,w = make_window(tmp_path)
    w.commit(world(hand={MEOW:1}))
    monkeypatch.setattr(QMessageBox,'question',lambda *args: (_ for _ in ()).throw(AssertionError('unexpected popup')))
    w.drop_card('hand','bench1',MEOW)
    button = w.battlefield_view.frames['bench1'].findChild(QPushButton,f'ability_bench1_{MEOW}')
    assert button and button.isEnabled()
    monkeypatch.setattr(QInputDialog,'getItem',lambda *args: ('',False))
    button.click()
    assert w.state.training['abilities_used']['killer']
    assert not w.state.training.get('pending_search')
    w.close()
    app.processEvents()


def test_pending_search_has_contextual_resume_without_generic_use_button(tmp_path,monkeypatch):
    app,w = make_window(tmp_path)
    w.commit(apply_effect(w.state,'TW-17133',defer_search=True))
    assert not w.battlefield_view.pending_search_button.isHidden()
    monkeypatch.setattr(QInputDialog,'getItem',lambda *args: ('',False))
    w.battlefield_view.pending_search_button.click()
    assert not w.state.training.get('pending_search')
    w.close()
    app.processEvents()


def test_effect_analysis_worker_and_manual_context(tmp_path):
    import time
    from test_effect_probability import isolated, cid_for
    from src.probability import Target
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path/'effect-analysis.db')
    w.analysis_model.setCurrentIndex(0)
    w.commit(isolated({cid_for('pokepad'):1}, [MOON,E]))
    assert w.analysis_model.currentIndex() == 0
    assert not w.effect_context.isEnabled()
    w.samples.setValue(100)
    w.targets = [Target(frozenset({MOON}))]
    w.start_analysis()
    deadline = time.monotonic()+15
    while w.thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert w.thread is None
    assert w.report['result']['targets'][0]['methods'][1]['probability'] == 1
    assert '不使用喵喵ex' in w.results.toPlainText()
    assert '下回合開始、尚未抽牌' in w.results.toPlainText()
    assert '95%' in w.desktop_layout.statistics.advanced.toPlainText()
    assert '寶可平板' in w.desktop_layout.strategy_steps.toPlainText()
    assert w.desktop_layout.statistics.rules_fold.button.text()=='分析說明與限制'
    assert not hasattr(w,'result_tabs')
    assert not hasattr(w,'branch_view')
    assert '啟發式' not in w.desktop_layout.strategy_steps.toPlainText()
    assert '最佳策略' in w.analysis_rules_view.toPlainText()
    assert w.report['result']['targets'][0]['methods'][1]['examples']
    assert w.report['effect_support'] == 'typed-held-or-used-orders-4'
    assert not hasattr(w, 'current_draws') and not hasattr(w, 'next_draws')
    assert w.report['result']['next_turn_draws'] == 0
    assert not w.report['result']['next_turn_actions']
    w.mode.setCurrentIndex(1)
    assert w.analysis_stale and w.report is not None and '過期' in w.desktop_layout.conditions.heading.text()
    assert w.analysis_rules_view.toPlainText()  # old snapshot and rules are preserved
    w.close()
    app.processEvents()


def test_field_editor_limits_pokemon_quantity_and_evolution_display(tmp_path):
    from src.battlefield_ui import TransferDialog
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path/'single-pokemon.db')
    s = world().transfer('TW-14196','deck','active').transfer(E,'deck','active',2)
    w.commit(s)
    frame = w.battlefield_view.frames['active']
    buttons = frame.findChildren(QPushButton,'fieldCard')
    assert any('超級路卡利歐ex' in b.text() for b in buttons)
    assert not any(b.text().startswith('利歐路 ') for b in buttons)
    dialog = TransferDialog(w,s,'deck','bench1',RIOLU)
    assert dialog.quantity.maximum() == 1
    dialog.card.setCurrentIndex(dialog.card.findData(E))
    assert dialog.quantity.maximum() > 1
    dialog.close()
    w.close()
    app.processEvents()
