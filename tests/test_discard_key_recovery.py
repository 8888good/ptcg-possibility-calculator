"""Key cards themselves start in discard: test the actual strategy objective."""
from copy import deepcopy
import pytest
from src.probability import Target
from src.shared_analysis import analyze
from test_current_effects37 import world,G,O,MEGA,C,L
from test_recovery_forest37 import N,W,sparse_discard

M='TW-18403'

def cases():
    def make(hand,target=MEGA,count=1,keep=None,**facts):
        s=world(hand,deck={G:1},**facts)
        return sparse_discard(s,keep if keep is not None else {target:count}),Target(frozenset({target}),count=count)
    rows=[]
    def add(name,pair,expected,native=False):rows.append((name,*pair,expected,native))
    add('no_recovery_source',make({}),[0,0])
    add('night_normal_pokemon',make({N:1}),[1,1],True)
    add('lana_normal_pokemon',make({W:1}),[1,1],True)
    add('night_rule_pokemon',make({N:1},target=O),[1,1],True)
    add('lana_rule_pokemon_forbidden',make({W:1},target=O),[0,0],True)
    add('lana_supporter_already_used',make({W:1},supporter_usage_count=1),[0,0],True)
    add('night_still_works_after_supporter_used',make({N:1},supporter_usage_count=1),[1,1])
    add('night_item_locked',make({N:1},item_locked=True),[0,0])
    add('lana_three_basic_energy',make({W:1},target=G,count=3,keep={G:3}),[1,1],True)
    add('one_night_cannot_recover_three',make({N:1},target=G,count=3,keep={G:3}),[0,0])
    add('neither_can_recover_supporter',make({N:1,W:1},target=L),[0,0])
    add('lana_going_first_turn_one',make({W:1}),[0,0])
    rows[-1][1].training.update(turn=1,first_player=True)
    add('night_going_first_turn_one',make({N:1}),[1,1])
    rows[-1][1].training.update(turn=1,first_player=True)
    for source,label in [(N,'draw_night_then_recover'),(W,'draw_lana_then_recover')]:
        s=sparse_discard(world({G:1},board={'active':{O:1}},deck={source:1,G:9}),{MEGA:1})
        add(label,(s,Target(frozenset({MEGA}))),[.1,.1],source==N)
    s=sparse_discard(world({M:1},deck={W:1,G:1}),{MEGA:1})
    add('meow_fetch_lana_then_recover',(s,Target(frozenset({MEGA}))),[1,0],True)
    s=sparse_discard(world({W:1},deck={G:1},prizes={MEGA:1}),{})
    add('prize_is_not_discard',(s,Target(frozenset({MEGA}))),[0,0])
    return rows

def run_case(state,target):
    return analyze(state,[target],samples=100,particle_limit=32).probability_report

@pytest.mark.parametrize('name,state,target,expected,native',cases(),ids=lambda v:v if isinstance(v,str) else None)
def test_discard_key_is_recovered_in_objective_with_legal_limits(name,state,target,expected,native):
    before=deepcopy(state.to_dict());r=run_case(state,target)
    assert [s['goal_probability'] for s in r['strategies']]==pytest.approx(expected),name
    assert len(r['strategies'])==r['strategy_comparison']['search_tasks']==2
    assert r['strategies'][1]['meowth_usage_probability']==0
    assert state.to_dict()==before
    for s in r['strategies']:
        if s['goal_probability'] and name!='prize_is_not_discard':
            breakdown=s['targets'][0]['deadlines']['current_turn']
            assert breakdown['discard_recovery']==pytest.approx(s['goal_probability'])
            assert breakdown['direct_draw']==0 and breakdown['deck_search']==0
