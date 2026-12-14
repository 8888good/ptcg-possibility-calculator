import json
import pytest
from src.models import GameState


def test_moves_conserve_cards_and_hand(state):
    moved = state.transfer('b', 'deck', 'hand', 2)
    assert moved.zones['hand']['b'] == 2
    assert state.zones['hand'] == {}
    moved = moved.transfer('b', 'hand', 'active')
    moved = moved.transfer('e', 'deck', 'active', 2)
    assert moved.zones['hand']['b'] == 1
    assert moved.battlefield['active'] == {'b': 1, 'e': 2}
    assert sum(moved.zones['board'].values()) == 3
    moved = moved.transfer('b', 'active', 'bench1')
    assert moved.zones['board']['b'] == 1
    moved = moved.transfer('b', 'bench1', 'discard')
    assert moved.zones['board']['b'] == 0
    assert moved.zones['discard']['b'] == 1
    assert sum(moved.pool().values()) + sum(sum(z.values()) for z in moved.zones.values()) == 60


def test_legacy_board_and_position_roundtrip(state):
    state.zones['board'] = {'b': 2, 'e': 3}
    legacy = state.to_dict()
    del legacy['battlefield']
    restored = GameState.from_dict(legacy)
    assert restored.unassigned_board() == {'b': 2, 'e': 3}
    placed = restored.transfer('b', 'unassigned', 'active')
    assert placed.zones['board']['b'] == 2
    assert placed.unassigned_board()['b'] == 1
    assert GameState.from_dict(json.loads(json.dumps(placed.to_dict()))) == placed


def test_bad_moves_and_duplicate_positions(state):
    for args in [('a', 'hand', 'active', 1), ('a', 'deck', 'hand', 5), ('a', 'deck', 'deck', 1)]:
        with pytest.raises(ValueError):
            state.transfer(*args)
    state.battlefield['active'] = {'b': 1}
    with pytest.raises(ValueError, match='場上位置'):
        state.validate(False)


def test_move_cannot_draw_unknown_prize(state):
    state.zones['discard'] = {'a': 4, 'b': 4, 'e': 46}
    state.unknown_prizes = 6
    with pytest.raises(ValueError, match='不足'):
        state.transfer('e', 'deck', 'hand')


def test_hand_editor_and_live_board(tmp_path, state):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    from src.battlefield_ui import CountDialog, TransferDialog
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path / 'battle.db')
    w.commit(state)
    d = CountDialog(w, w.state)
    d.spins['b'].setValue(2)
    d.spins['e'].setValue(5)
    d.search.setText('測試')
    assert '7 張' in d.total.text()
    assert w.state.zones['hand'] == {}
    w.commit(d.value())
    assert w.battlefield_view.hand_badge.text() == '手牌 7 張'
    dialog = TransferDialog(w, w.state, 'hand', 'active', 'b')
    w.commit(dialog.value())
    assert w.battlefield_view.hand_badge.text() == '手牌 6 張'
    assert w.state.battlefield['active']['b'] == 1
    w.undo()
    assert w.battlefield_view.hand_badge.text() == '手牌 7 張'
    w.redo()
    w.adjust_hand('b', -1)
    assert w.state.zones['hand']['b'] == 0
    assert w.state.battlefield['active']['b'] == 1
    d.close()
    dialog.close()
    w.close()
    app.processEvents()


def test_prize_editor_updates_known_and_unknown_together(tmp_path, state):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from src.battlefield_ui import CountDialog
    app = QApplication.instance() or QApplication([])
    state.unknown_prizes = 6
    d = CountDialog(None, state, 'prize')
    d.spins['a'].setValue(1)
    d.unknown.setValue(5)
    updated = d.value()
    assert updated.unknown_prizes == 5
    assert updated.zones['prize']['a'] == 1
    assert state.unknown_prizes == 6 and not state.zones['prize']
    d.close()
    app.processEvents()


def test_remove_card_after_board_moves(tmp_path, state):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path / 'remove.db')
    moved = state.transfer('b', 'deck', 'active').transfer('b', 'active', 'deck')
    w.commit(moved)
    w.table.setCurrentCell(w.ids.index('b'), 0)
    w.remove_card()
    assert 'b' not in w.state.deck.cards
    assert all('b' not in slot for slot in w.state.battlefield.values())
    w.close()
    app.processEvents()
