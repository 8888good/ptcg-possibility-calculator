import random
import pytest
from src.probability import Target
from src.training import apply_effect,finish_ultra_search,begin_turn
from src.effect_probability import Policy
from src.holding_probability import analyze_holding
from src.goal_progress import fulfilled,target_counts,used_fulfilled,ensure
from test_effect_probability import isolated,cid_for,MEGA
from test_advanced import E,MOON,SUN,RIOLU,MEOW


def boss_id(state):return next(cid for cid,card in state.deck.cards.items() if card.name=='老大的指令')


def test_moon_draws_and_plays_boss_counts_used_even_with_empty_final_hand():
    base=isolated({},[E]);boss=boss_id(base)
    state=isolated({E:1},[boss,E,E],{'active':{SUN:1},'bench1':{MOON:1}})
    goals=[Target(frozenset({boss}))]
    final,success,_=Policy(state,goals,'AND').run(state)
    assert success and final.zones['hand'].get(boss,0)==0
    assert used_fulfilled(final,goals)
    assert final.training['supporter_used']


def test_initial_hand_washed_away_is_not_latched_as_success():
    base=isolated({},[E]);boss=boss_id(base)
    state=isolated({boss:1,cid_for('lillie'):1},[E]*8+[MEGA]*3+[SUN]*2)
    goals=[Target(frozenset({boss}))]
    failed=None
    for seed in range(50):
        copy=state.clone();copy.training['seed']=seed
        after=apply_effect(copy,cid_for('lillie'))
        if not after.zones['hand'].get(boss,0):failed=after;break
    assert failed is not None
    assert not fulfilled(failed,goals)


def test_cost_is_not_use_and_a_recovered_used_copy_is_counted_once():
    ball,stretcher=cid_for('ultra_ball'),cid_for('stretcher')
    state=isolated({ball:1,stretcher:1,E:2},[MEGA,E])
    state=apply_effect(state,ball,discard={E:2},defer_search=True)
    state=finish_ultra_search(state,MEGA)
    assert fulfilled(state,[Target(frozenset({ball}))])
    assert not fulfilled(state,[Target(frozenset({E}))])
    # A used Pokemon placed on the board, then returned and recovered, stays one copy.
    from src.advanced_effects import play_hand_to_slot
    state=isolated({MEOW:1,stretcher:1},[E])
    state=play_hand_to_slot(state,MEOW,'bench1')
    state=state.transfer(MEOW,'bench1','discard')
    state.training.pop('bench_trigger',None)
    state=apply_effect(state,stretcher,target=MEOW)
    assert target_counts(state,[Target(frozenset({MEOW}),2)])==[1]
    assert not fulfilled(state,[Target(frozenset({MEOW}),2)])


def test_two_distinct_copies_used_and_held_can_meet_two_card_goal():
    ball=cid_for('ultra_ball')
    state=isolated({ball:2,E:2},[MEGA,E])
    state=apply_effect(state,ball,discard={E:2},defer_search=True)
    state=finish_ultra_search(state,MEGA)
    assert target_counts(state,[Target(frozenset({ball}),2)])==[2]


def test_order_comparison_uses_both_complete_trials_and_real_supporter_limit():
    base=isolated({},[E]);boss=boss_id(base)
    state=isolated({cid_for('lillie'):1,E:1},[boss]+[E]*7+[MEGA]*3+[SUN]+[cid_for('ultra_ball')]*3+[cid_for('gong')]*2,
                   {'active':{SUN:1},'bench1':{MOON:1}})
    result=analyze_holding(state,[Target(frozenset({boss}))],samples=100,seed=17)
    plan=result['plans'][0];a,b=plan['orders']
    assert a['examples'][0]['steps'][0]['kind']=='ability'
    assert b['examples'][0]['steps'][0]['kind']=='supporter'
    assert a['used_probability']>0 and b['used_probability']==0
    assert a['denominator']==b['denominator']==100
    assert plan['probability']==max(a['probability'],b['probability'])
    assert plan['order_comparison']['difference']==pytest.approx(a['probability']-b['probability'])


def test_progress_and_use_flags_reset_at_next_turn():
    ball=cid_for('ultra_ball')
    state=isolated({ball:1,E:2},[MEGA,E,E])
    state=apply_effect(state,ball,discard={E:2},defer_search=True)
    state=finish_ultra_search(state,MEGA)
    assert used_fulfilled(state,[Target(frozenset({ball}))])
    state=begin_turn(state)
    assert not used_fulfilled(state,[Target(frozenset({ball}))])


def test_small_world_has_exactly_same_acquisition_but_different_actual_use():
    base=isolated({},[E]);boss=boss_id(base)
    state=isolated({cid_for('lillie'):1,E:1},[boss,E,E],{'active':{SUN:1},'bench1':{MOON:1}})
    report=analyze_holding(state,[Target(frozenset({boss}))],samples=20)['plans'][0]
    a,b=report['orders']
    assert a['probability']==b['probability']==1
    assert a['used_probability']==1 and b['used_probability']==0
    assert a['held_probability']==0 and b['held_probability']==1
    assert not report['order_comparison']['clear_difference']


def test_actual_use_before_analysis_is_preserved_without_reading_private_order():
    base=isolated({},[E]);boss=boss_id(base)
    state=isolated({boss:1},[E,E])
    state=apply_effect(state,boss)
    result=analyze_holding(state,[Target(frozenset({boss}))],samples=10)
    assert result['plans'][0]['probability']==1
    assert result['plans'][0]['used_probability']==1
