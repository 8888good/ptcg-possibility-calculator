from fractions import Fraction
from collections import Counter
import random
import pytest
from src.models import GameState
from src.probability import Target,exact_draw
from src.effect_probability import sample_world


def test_fixed_deck_count_conditions_prizes_instead_of_double_removing(state):
    state.unknown_prizes=6;state.known_deck_counts={'a':2}
    assert exact_draw(state,[Target(frozenset({'a'}))],1)==Fraction(2,54)
    assert exact_draw(state,[Target(frozenset({'b'}))],1)==Fraction(4*52,56*54)
    for seed in range(30):
        sampled=sample_world(state,random.Random(seed))
        assert Counter(sampled.training['deck_order'])['a']==2
        assert Counter(sampled.training['prizes'])['a']==2
        assert len(sampled.training['deck_order'])==54
    assert GameState.from_dict(state.to_dict()).known_deck_counts=={'a':2}


def test_all_target_prized_means_zero_real_deck_draw_and_search(state):
    state.unknown_prizes=6;state.known_deck_counts={'a':0}
    assert exact_draw(state,[Target(frozenset({'a'}))],20)==0
    for seed in range(10):assert 'a' not in sample_world(state,random.Random(seed)).training['deck_order']


def test_joint_conditional_draw_matches_small_world_enumeration(state):
    state.zones['discard']={'a':2,'b':2,'e':50}
    state.unknown_prizes=2;state.known_deck_counts={'a':1}
    assert state.deck_size()==4
    assert exact_draw(state,[Target(frozenset({'a'})),Target(frozenset({'b'}))],2)==Fraction(1,4)


def test_impossible_total_prizes_rejected(state):
    state.unknown_prizes=6;state.known_deck_counts={'a':0,'b':0}
    with pytest.raises(ValueError,match='卡獎合計'):state.validate()


def test_deck_moves_update_known_counts_and_keep_known_prizes(state):
    state.unknown_prizes=6;state.known_deck_counts={'a':2}
    moved=state.transfer('a','deck','hand')
    assert moved.known_deck_counts['a']==1 and state.known_deck_counts['a']==2
    assert moved.pool()['a']-moved.known_deck_counts['a']==2


def test_dialog_pairs_deck_and_total_prizes_without_mutating_on_cancel(state):
    from PySide6.QtWidgets import QApplication
    from src.deck_counts_ui import DeckCountsDialog
    app=QApplication.instance() or QApplication([])
    state.unknown_prizes=6
    dialog=DeckCountsDialog(None,state,{'a'})
    check,deck,prize,_=dialog.rows['a']
    check.setChecked(True);prize.setValue(1)
    assert deck.value()==3
    candidate=dialog.value()
    assert candidate.known_deck_counts=={'a':3} and not state.known_deck_counts
    check.setChecked(False)
    assert not dialog.value().known_deck_counts
    dialog.close()
