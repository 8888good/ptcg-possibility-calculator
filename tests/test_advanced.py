from collections import Counter
from pathlib import Path
import json
import pytest
from src.models import GameState, Card
from src.importers import import_text
from src.training import apply_effect, finish_ultra_search, begin_turn, draw_one
from src.advanced_effects import search_targets, use_ability, play_hand_to_slot, top_pokemon

E = 'basic-energy:鬥'
RIOLU = 'TW-14186'
MOON = 'TW-16842'
SUN = 'TW-16843'
MEOW = 'TW-18038'


def world(hand=None, board=None, turn=1):
    s = import_text((Path(__file__).parents[1]/'examples/turziW-cHLVVq-ydvpHm.json').read_text(encoding='utf-8'))
    s.zones['hand'] = hand or {'TW-17133':1,'TW-14200':1,'TW-18313':1,E:1}
    for slot, cards in (board or {'active':{RIOLU:1}}).items():
        s.battlefield[slot] = dict(cards)
        for cid,q in cards.items(): s.zones['board'][cid] = s.zones['board'].get(cid,0)+q
    pool = Counter(s.pool())
    prizes = []
    for cid in [E]+[k for k in pool if k != E]:
        take = min(pool[cid],6-len(prizes))
        prizes.extend([cid]*take)
        pool[cid] -= take
        if len(prizes) == 6: break
    s.unknown_prizes = 6
    s.training = {'seed':41,'mulligans':0,'rng_step':0,'turn':turn,'first_player':False,'supporter_used':False,
                  'deck_order':list(pool.elements()),'prizes':prizes,'log':[],
                  'entered_turn':{slot:0 for slot in s.battlefield if slot != 'stadium' and s.battlefield[slot]}}
    s.validate()
    return s


def test_search_filters_and_paid_cancel():
    s = world()
    pad = search_targets(s,'pokepad')
    assert 'TW-13982' in pad and MEOW not in pad and 'TW-14196' not in pad
    gong = search_targets(s,'gong')
    assert RIOLU in gong and E in gong and MEOW not in gong and 'TW-13982' not in gong
    pending = apply_effect(s,'TW-17133',defer_search=True)
    assert pending.zones['discard']['TW-17133'] == 1
    canceled = finish_ultra_search(pending)
    assert not canceled.training.get('pending_search')
    result = apply_effect(s,'TW-14200',target=E)
    assert result.zones['hand'][E] == 2
    with pytest.raises(ValueError): apply_effect(s,'TW-17133',target=MEOW)


def test_unknown_traits_reject_without_spending():
    s = world()
    s.deck.cards['unknown'] = Card('unknown','未知測試寶可夢','I','basic_pokemon')
    s.deck.counts['unknown'] = 1
    s.deck.counts[E] -= 1
    s.training['deck_order'].remove(E)
    s.training['deck_order'].append('unknown')
    before = s.to_dict()
    with pytest.raises(ValueError, match='尚未核對'): apply_effect(s,'TW-17133',defer_search=True)
    assert s.to_dict() == before


def test_switch_swaps_whole_stacks_and_entry_tracking():
    s = world(board={'active':{RIOLU:1,E:2},'bench1':{SUN:1}})
    s.training['entered_turn'] = {'active':0,'bench1':1}
    result = apply_effect(s,'TW-18313',target='bench1')
    assert result.battlefield['active'] == {SUN:1}
    assert result.battlefield['bench1'] == {RIOLU:1,E:2}
    assert result.training['entered_turn'] == {'active':1,'bench1':0}
    assert result.zones['board'] == s.zones['board']
    assert result.zones['discard']['TW-18313'] == 1


def test_moon_cycle_cost_condition_shared_limit_and_reset():
    s = world(hand={E:2},board={'active':{RIOLU:1},'bench1':{MOON:1},'bench2':{SUN:1},'bench3':{MOON:1}})
    result = use_ability(s,'bench1',E)
    assert sum(result.zones['hand'].values()) == 4
    assert result.zones['discard'][E] == 1
    with pytest.raises(ValueError,match='本回合'): use_ability(result,'bench3',E)
    next_turn = begin_turn(result)
    assert use_ability(next_turn,'bench3',E).training['abilities_used']['moon_cycle']
    no_sun = world(hand={E:1},board={'active':{RIOLU:1},'bench1':{MOON:1}})
    with pytest.raises(ValueError,match='太陽岩'): use_ability(no_sun,'bench1',E)


def test_meow_entry_window_search_and_stadium_block():
    s = world(hand={MEOW:1,E:1})
    placed = play_hand_to_slot(s,MEOW,'bench1')
    assert placed.training['bench_trigger']['slot'] == 'bench1'
    pending = use_ability(placed,'bench1')
    assert pending.training['abilities_used']['killer']
    assert 'TW-14019' in search_targets(pending,'meow_catch')
    found = finish_ultra_search(pending,'TW-14019')
    assert found.zones['hand']['TW-14019'] == 1
    bounced = found.transfer(MEOW,'bench1','hand')
    replayed = play_hand_to_slot(bounced,MEOW,'bench2')
    assert not replayed.training.get('bench_trigger')
    with pytest.raises(ValueError): use_ability(replayed,'bench2')
    with pytest.raises(ValueError,match='當下'): use_ability(draw_one(placed),'bench1')
    setup = play_hand_to_slot(world(hand={MEOW:1},turn=0),MEOW,'bench1')
    assert 'bench_trigger' not in setup.training
    blocked = world(hand={MEOW:1},board={'active':{RIOLU:1},'stadium':{'TW-14849':1}})
    blocked = play_hand_to_slot(blocked,MEOW,'bench1')
    with pytest.raises(ValueError,match='監視塔'): use_ability(blocked,'bench1')


def test_energy_and_evolution_rules_preserve_world():
    s = world(hand={E:2,'TW-14196':1})
    attached = play_hand_to_slot(s,E,'active')
    assert attached.training is not None and attached.battlefield['active'][E] == 1
    with pytest.raises(ValueError,match='每回合'): play_hand_to_slot(attached,E,'active')
    with pytest.raises(ValueError,match='第一個'): play_hand_to_slot(s,'TW-14196','active')
    next_turn = begin_turn(attached)
    evolved = play_hand_to_slot(next_turn,'TW-14196','active')
    assert top_pokemon(evolved,'active') == 'TW-14196'
    assert evolved.battlefield['active'][RIOLU] == 1
    assert evolved.training is not None


def test_legacy_missing_entry_turn_is_not_assumed():
    s = world(hand={'TW-14196':1},turn=2)
    s.training.pop('entered_turn')
    with pytest.raises(ValueError,match='入場回合'): play_hand_to_slot(s,'TW-14196','active')


def test_drag_drop_payload_and_ui_state(tmp_path):
    pytest.importorskip('PySide6')
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDropEvent
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    from src.dragdrop_ui import CARD_MIME, DragCardButton
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path/'drag.db')
    w.show_error = lambda error: None
    w.commit(world(hand={SUN:1,'TW-17133':1}))
    view = w.battlefield_view
    card = next(b for b in view.findChildren(DragCardButton) if b.payload['source']=='hand' and b.payload['card_id']==SUN)
    raw = json.dumps(card.payload).encode()
    assert view.decode_card(raw)['card_id'] == SUN
    mime = QMimeData()
    mime.setData(CARD_MIME,raw)
    event = QDropEvent(QPointF(20,20),Qt.DropAction.MoveAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    view.frames['bench1'].dropEvent(event)
    assert w.state.battlefield['bench1'][SUN] == 1
    assert w.state.zones['hand'][SUN] == 0
    assert view.decode_card(raw) is None  # the old view token is stale
    before = w.state.to_dict()
    w.drop_card('hand','bench2','TW-17133')
    assert w.state.to_dict() == before
    assert w.status.parent() is w.analysis_page
    assert w.cancel.parent() is w.progress_panel
    called = []
    w.use_effect = called.append
    w.drop_card('hand','use','TW-17133')
    assert called == ['TW-17133']
    w.close()
    app.processEvents()


def test_external_drop_and_canceled_effect_do_not_mutate(tmp_path, monkeypatch):
    pytest.importorskip('PySide6')
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDropEvent
    from PySide6.QtWidgets import QApplication, QDialog
    from src.ui import MainWindow
    from src.battlefield_ui import EffectDialog
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path/'cancel-drop.db')
    w.commit(world())
    before = w.state.to_dict()
    mime = QMimeData()
    mime.setText('TW-17133')
    event = QDropEvent(QPointF(20,20),Qt.DropAction.CopyAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    w.battlefield_view.use_zone.dropEvent(event)
    assert not event.isAccepted()
    monkeypatch.setattr(EffectDialog, 'exec', lambda _: QDialog.DialogCode.Rejected)
    w.drop_card('hand','use','TW-17133')
    assert w.state.to_dict() == before
    w.close()
    app.processEvents()


def test_analysis_cancel_stays_enabled_in_analysis_page(tmp_path):
    pytest.importorskip('PySide6')
    import time
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    from src.probability import Target
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path/'cancel-job.db')
    w.commit(world())
    w.targets = [Target(frozenset({RIOLU}))]
    w.start_analysis()
    assert w.tabs.currentIndex() == w.analysis_tab
    assert w.cancel.isEnabled()
    assert not w.analysis_content.isEnabled()
    w.cancel.click()
    deadline = time.monotonic()+10
    while w.thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert w.thread is None and not w.busy
    assert w.tabs.currentIndex() == w.analysis_tab
    w.close()
    app.processEvents()
