from collections import Counter
from fractions import Fraction
import random
import pytest
from src.deck_knowledge import analysis_state
from src.training import apply_effect,finish_ultra_search,draw_one
from src.effect_probability import sample_world
from src.acquisition_probability import analyze_acquisition
from src.probability import Target,exact_draw
from src.models import GameState
from test_effect_probability import isolated,cid_for,MEGA
from test_advanced import E,RIOLU,SUN


def searched():
    state=isolated({cid_for('ultra_ball'):1,E:2},[MEGA]*3+[E]*4,prizes=2)
    return apply_effect(state,cid_for('ultra_ball'),discard={E:2},target=MEGA)


def assert_composition(state):
    assert state.training['full_deck_observed']
    assert state.known_deck_counts=={cid:Counter(state.training['deck_order'])[cid] for cid in state.deck.cards}


def test_search_allows_analysis_without_revealing_prizes():
    state=searched();before=state.to_dict();remaining=state.known_deck_counts[MEGA]
    assert_composition(state)
    assert state.unknown_prizes==2 and not state.zones['prize']
    assert exact_draw(state,[Target(frozenset({MEGA}),2)],1)==Fraction(remaining,state.deck_size())
    result=analyze_acquisition(state,[Target(frozenset({MEGA}))],samples=10)
    assert result['overall']['plans'][0]['probability']==1
    assert state.to_dict()==before


@pytest.mark.parametrize('key',['ultra_ball','pokepad','gong'])
def test_each_search_path_records_composition_on_completion(key):
    state=isolated({cid_for(key):1,E:2},[MEGA,RIOLU,SUN,E,E],prizes=2)
    pending=apply_effect(state,cid_for(key),discard={E:2} if key=='ultra_ball' else {},defer_search=True)
    assert not pending.training.get('full_deck_observed')
    with pytest.raises(ValueError,match='檢索'):analyze_acquisition(pending,[Target(frozenset({MEGA}))],samples=5)
    final=finish_ultra_search(pending)
    assert_composition(final)
    assert final.unknown_prizes==2


def test_draw_and_hand_shuffle_keep_observed_counts_current():
    state=isolated({cid_for('ultra_ball'):1,cid_for('lillie'):1,E:2},[MEGA]*2+[E]*4,prizes=2)
    state=apply_effect(state,cid_for('ultra_ball'),discard={E:2})
    state=draw_one(state);assert_composition(state)
    state=apply_effect(state,cid_for('lillie'));assert_composition(state)
    assert state.unknown_prizes==2


def test_legacy_search_flag_recovers_composition_and_not_saved_deck_order():
    state=searched();state.known_deck_counts={}
    for key in ('full_deck_observed','deck_knowledge_source'):state.training.pop(key,None)
    before=state.to_dict();fixed=analysis_state(state)
    assert_composition(fixed)
    assert state.to_dict()==before
    assert_composition(GameState.from_dict(state.to_dict()))
    other=state.clone();other.training['deck_order'].reverse()
    goals=[Target(frozenset({MEGA}))]
    assert analyze_acquisition(state,goals,samples=8)==analyze_acquisition(other,goals,samples=8)


def test_unobserved_or_regenerated_private_world_is_not_read_as_public_knowledge():
    state=isolated({},[MEGA,E,E],prizes=1)
    assert not analysis_state(state).known_deck_counts
    state.training.update(search_observed=True,log=['完成高級球：未取得寶可夢，重洗牌庫。','依牌庫／卡獎已知張數重新配置隱藏牌庫。'])
    fixed=analysis_state(state)
    assert not fixed.known_deck_counts and not fixed.training['search_observed']
    sampled=sample_world(fixed,random.Random(11))
    assert not sampled.training.get('full_deck_observed')


def test_hypothetical_prize_edit_can_release_other_observed_counts():
    from PySide6.QtWidgets import QApplication
    from src.deck_counts_ui import DeckCountsDialog
    app=QApplication.instance() or QApplication([])
    state=searched();dialog=DeckCountsDialog(None,state,{MEGA})
    check,deck,prize,_=dialog.rows[MEGA]
    dialog.reset_other.setChecked(True)
    deck.setValue(1 if deck.value()!=1 else 0)
    result=dialog.value()
    assert set(result.known_deck_counts)=={MEGA}
    assert not result.training['search_observed']
    assert not result.training['full_deck_observed']
    dialog.close()
