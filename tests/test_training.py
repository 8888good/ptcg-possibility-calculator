from collections import Counter
import json
import pytest
from src.models import Card, Deck, GameState
from src.training import (EFFECTS, deal_opening, begin_turn, draw_one, take_prize, reveal_prizes,
                          apply_effect, effect_key, eligible_targets, finish_ultra_search)
from src.probability import exact_draw, Target


@pytest.fixture
def practice():
    cards = {key: Card(key, name, 'I', effect_text=text) for key, (name, text) in EFFECTS.items()}
    cards['b'] = Card('b', '測試基礎寶可夢', 'H', 'basic_pokemon')
    cards['e'] = Card('e', '基本火能量', kind='basic_energy', basic_energy_type='火')
    return GameState(Deck('效果測試用合成牌組', cards, {'ultra_ball':4, 'lillie':4, 'stretcher':4, 'b':4, 'e':44}), unknown_prizes=0)


def arranged(state, hand=None, discard=None, first=False, turn=1):
    s = GameState(state.deck, unknown_prizes=6)
    s.zones['hand'] = hand or {'ultra_ball':1, 'lillie':1, 'stretcher':1, 'e':4}
    s.zones['discard'] = discard or {}
    pool = s.pool()
    pool['e'] -= 6
    s.training = {'seed':7, 'mulligans':0, 'rng_step':0, 'turn':turn, 'first_player':first,
                  'supporter_used':False, 'prizes':['e']*6,
                  'deck_order':[cid for cid, q in pool.items() for _ in range(q)], 'log':[]}
    s.validate()
    return s


def test_opening_distribution_conservation_and_retry(practice):
    retries = 0
    for seed in range(100):
        s = deal_opening(practice, seed)
        assert sum(s.zones['hand'].values()) == 7
        assert s.zones['hand'].get('b', 0) >= 1
        assert s.unknown_prizes == 6 and not s.zones['prize']
        assert len(s.training['prizes']) == 6
        assert len(s.training['deck_order']) == s.deck_size() == 47
        all_cards = Counter(s.zones['hand']) + Counter(s.training['prizes']) + Counter(s.training['deck_order'])
        assert all_cards == Counter(practice.deck.counts)
        retries += s.training['mulligans']
    assert retries > 0


def test_seed_history_and_legacy_roundtrip(practice):
    first, again = deal_opening(practice, 17), deal_opening(practice, 17)
    assert first.training == again.training
    second = deal_opening(first, 18)
    assert len(second.opening_history) == 2
    assert GameState.from_dict(json.loads(json.dumps(second.to_dict()))) == second
    assert not practice.zones['hand']


def test_no_basics_fails_before_drawing(practice):
    from dataclasses import replace
    practice.deck.cards['b'] = replace(practice.deck.cards['b'], kind='pokemon')
    with pytest.raises(ValueError, match='基礎寶可夢'):
        deal_opening(practice)


def test_turn_draw_and_supporter_restrictions(practice):
    s = deal_opening(practice, 5, first_player=True)
    with pytest.raises(ValueError, match='戰鬥場'):
        begin_turn(s)
    s = s.transfer('b', 'hand', 'active')
    assert s.training is not None
    first = begin_turn(s)
    assert first.training['turn'] == 1
    assert sum(first.zones['hand'].values()) == 7
    s = arranged(practice, first=True)
    with pytest.raises(ValueError, match='先攻'):
        apply_effect(s, 'lillie')
    s.training['turn'] = 0
    with pytest.raises(ValueError, match='準備階段'):
        apply_effect(s, 'ultra_ball', {'e':2}, 'b')


def test_lillie_shuffles_hand_and_keeps_prizes(practice):
    s = arranged(practice)
    original = s.to_dict()
    result = apply_effect(s, 'lillie')
    assert sum(result.zones['hand'].values()) == 8
    assert result.zones['discard']['lillie'] == 1
    assert result.training['prizes'] == s.training['prizes']
    assert result.training['supporter_used']
    assert s.to_dict() == original
    if result.zones['hand'].get('lillie'):
        with pytest.raises(ValueError, match='已經使用支援者'):
            apply_effect(result, 'lillie')


def test_lillie_six_after_taking_prize(practice):
    s = take_prize(arranged(practice))
    result = apply_effect(s, 'lillie')
    assert sum(result.zones['hand'].values()) == 6
    assert len(result.training['prizes']) == 5


def test_ultra_ball_cost_target_and_cancel(practice):
    s = arranged(practice)
    for cost in [{'e':1}, {'ultra_ball':1, 'e':1}, {'e':3}]:
        with pytest.raises(ValueError):
            apply_effect(s, 'ultra_ball', cost, 'b')
    result = apply_effect(s, 'ultra_ball', {'e':2}, 'b')
    assert result.zones['hand']['b'] == 1
    assert result.zones['discard']['ultra_ball'] == 1
    assert result.zones['discard']['e'] == 2
    assert s.zones['hand']['ultra_ball'] == 1
    pending = apply_effect(s, 'ultra_ball', {'e':2}, defer_search=True)
    assert pending.training['pending_search']
    with pytest.raises(ValueError, match='完成'):
        draw_one(pending)
    canceled = finish_ultra_search(pending)
    assert canceled.zones['discard']['ultra_ball'] == 1
    assert not canceled.training.get('pending_search')
    selected = finish_ultra_search(pending, 'b')
    assert selected.zones['hand']['b'] == 1
    assert pending.training['pending_search']


def test_stretcher_recovery_and_invalid_targets(practice):
    s = arranged(practice, discard={'b':1, 'e':1, 'lillie':1})
    assert eligible_targets(s, 'stretcher') == {'b':1, 'e':1}
    result = apply_effect(s, 'stretcher', target='b')
    assert result.zones['discard']['b'] == 0
    assert result.zones['hand']['b'] == 1
    assert result.zones['discard']['stretcher'] == 1
    with pytest.raises(ValueError):
        apply_effect(s, 'stretcher', target='lillie')


def test_reveal_and_draw_private_world(practice):
    s = arranged(practice)
    top = s.training['deck_order'][0]
    result = draw_one(s)
    assert result.zones['hand'][top] == s.zones['hand'].get(top, 0)+1
    assert result.training['deck_order'] == s.training['deck_order'][1:]
    revealed = reveal_prizes(result)
    assert revealed.unknown_prizes == 0
    assert sum(revealed.zones['prize'].values()) == 6
    assert len(take_prize(revealed).training['prizes']) == 0


def test_manual_edits_end_world_and_solver_cannot_peek(practice):
    s = arranged(practice)
    another = s.clone()
    another.training['deck_order'].reverse()
    # Move a different unknown card into a prize, keeping all public data equal.
    another.training['deck_order'][0], another.training['prizes'][0] = another.training['prizes'][0], another.training['deck_order'][0]
    target = [Target(frozenset({'b'}))]
    assert exact_draw(s, target, 1) == exact_draw(another, target, 1)
    changed = s.transfer('b', 'deck', 'hand')
    assert changed.training is None
    assert s.training is not None


def test_unsupported_text_not_matched_by_name(practice):
    from dataclasses import replace
    assert effect_key(practice.deck.cards['lillie']) == 'lillie'
    assert effect_key(replace(practice.deck.cards['lillie'], effect_text='其他效果')) is None


def test_ui_opening_undo_and_cost_preview(tmp_path, practice):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication, QPushButton,QToolButton
    from src.ui import MainWindow
    from src.battlefield_ui import EffectDialog, CountDialog
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path / 'practice-ui.db')
    w.commit(practice)
    turn_menu=next(b.menu() for b in w.battlefield_view.findChildren(QToolButton) if b.text()=='回合與抽牌')
    next(a for a in turn_menu.actions() if a.text()=='測起手').trigger()
    assert w.state.training is not None
    assert w.battlefield_view.hand_badge.text() == '手牌 7 張'
    assert '重抽' in w.battlefield_view.opening_label.text()
    before_draw = w.state.deck_size()
    next(b for b in w.battlefield_view.findChildren(QPushButton) if b.text() == '記錄抽牌').click()
    assert w.state.deck_size() == before_draw-1
    w.undo()
    w.undo()
    assert w.state.training is None
    w.redo()
    assert w.state.training is not None
    s = arranged(practice)
    dialog = EffectDialog(w, s)
    assert dialog.card.currentData() == 'ultra_ball'
    assert dialog.target.count() == 1
    assert '支付' in dialog.target.itemText(0)
    dialog.cost_spins['e'].setValue(2)
    pending = dialog.value()
    assert pending.training['pending_search']
    assert s.zones['hand']['e'] == 4
    editor = CountDialog(w, s)
    editor.spins['e'].setValue(3)
    assert editor.value().training is None
    dialog.close()
    editor.close()
    w.close()
    app.processEvents()


def test_setup_only_basics_and_deckout_ends_game(practice):
    s = deal_opening(practice, 5)
    s = s.transfer('b', 'hand', 'active')
    s = s.transfer('e', 'hand', 'active')
    with pytest.raises(ValueError, match='準備階段'):
        begin_turn(s)
    s = arranged(practice)
    s.training['deck_order'].remove('b')
    s.zones['board']['b'] = 1
    s.battlefield['active']['b'] = 1
    for cid in s.training['deck_order']:
        s.zones['discard'][cid] = s.zones['discard'].get(cid, 0)+1
    s.training['deck_order'] = []
    ended = begin_turn(s)
    assert ended.training['game_over']
    with pytest.raises(ValueError, match='結束'):
        draw_one(ended)


def test_lillie_draws_available_cards_without_instant_deckout(practice):
    s = arranged(practice, hand={'lillie':1})
    excess = s.training['deck_order'][2:]
    s.training['deck_order'] = s.training['deck_order'][:2]
    for cid in excess:
        s.zones['discard'][cid] = s.zones['discard'].get(cid, 0)+1
    result = apply_effect(s, 'lillie')
    assert sum(result.zones['hand'].values()) == 2
    assert not result.training.get('game_over')
    assert result.deck_size() == 0


def test_analysis_rejects_unmodeled_search_information(practice):
    s = apply_effect(arranged(practice), 'ultra_ball', {'e':2}, 'b')
    assert exact_draw(s, [Target(frozenset({'b'}))], 1)==1
    assert s.unknown_prizes==6 and not s.zones['prize']
    revealed = reveal_prizes(s)
    assert exact_draw(revealed, [Target(frozenset({'b'}))], 1) == 1
